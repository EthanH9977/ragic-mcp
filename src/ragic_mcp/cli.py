"""Command-line entry: `ragic-mcp [setup|show|clear|serve|<data-cmd>]`.

`serve` (default) launches the MCP server over stdio.
`setup` / `show` / `clear` manage local credentials at ~/.config/ragic-mcp/config.json.

Data commands (read/write Ragic records directly):
  list-sheets, list-records, get-record, search, filter-help,
  create-record, update-record, delete-record, approve, lock, unlock
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import re
import stat
import subprocess
import sys

from .client import RagicClient, RagicError
from .config import ConfigError, config_path, load_config, mask_key, save_config

_CONFIG_TEMPLATE = {
    "RAGIC_SERVER": "ap5.ragic.com",
    "RAGIC_ACCOUNT": "your_account_here",
    "RAGIC_API_KEY": "paste_your_api_key_here",
}

_TEMPLATE_HINT = """\
# How to fill this in:
#   RAGIC_SERVER  — one of www.ragic.com / na3.ragic.com / ap5.ragic.com / eu2.ragic.com
#   RAGIC_ACCOUNT — the segment right after the host in your Ragic sheet URL
#                   (e.g. in https://ap5.ragic.com/mycompany/sales/1 it is "mycompany")
#   RAGIC_API_KEY — from Ragic > Personal Settings > Account Setup > API key
#
# Save the file (Cmd+S / Ctrl+S) and close the editor.
# Then restart your MCP client (Claude Desktop / Claude Code) to pick it up.
# Run `ragic-mcp show` to verify (the key will be masked).
"""


def _open_in_editor(path) -> None:
    system = platform.system()
    if system == "Darwin":
        # -e forces TextEdit (GUI), so non-technical users don't land in vim
        subprocess.run(["open", "-e", str(path)], check=False)
    elif system == "Windows":
        subprocess.run(["notepad", str(path)], check=False)
    else:
        editor = os.environ.get("EDITOR") or os.environ.get("VISUAL") or "nano"
        subprocess.run([editor, str(path)], check=False)


_RAGIC_HOST_RE = re.compile(r"^[a-z0-9-]+\.ragic\.com$", re.IGNORECASE)


def cmd_setup(server: str | None, account: str | None, api_key: str | None) -> int:
    # Non-interactive path: all three flags provided. Used by AI agents
    # bootstrapping the install on behalf of a user.
    if server and account and api_key:
        if not _RAGIC_HOST_RE.match(server):
            print(
                f"  ! refusing {server!r}: must be a *.ragic.com host",
                file=sys.stderr,
            )
            return 2
        path = save_config(server, account, api_key)
        print(f"Saved to {path} (permission 0600).")
        print("Restart your MCP client to pick it up.")
        return 0

    if any([server, account, api_key]) and not all([server, account, api_key]):
        print(
            "  ! --server, --account, --api-key must all be given together "
            "(or omit all to use the interactive editor flow)",
            file=sys.stderr,
        )
        return 2

    # Interactive editor path.
    path = config_path()
    created = not path.exists()

    if created:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(_CONFIG_TEMPLATE, indent=2), encoding="utf-8")
        path.chmod(stat.S_IRUSR | stat.S_IWUSR)  # 0600

    print(f"{'Created' if created else 'Editing'} config: {path}")
    print(f"Permission: 0o{stat.S_IMODE(path.stat().st_mode):o}")
    print()
    print(_TEMPLATE_HINT)
    print(f"Opening {path} in your default text editor…")
    _open_in_editor(path)
    return 0


def cmd_show() -> int:
    try:
        cfg = load_config()
    except ConfigError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)
    if not cfg:
        print("(no config — run `ragic-mcp setup` first)")
        return 0
    print(f"Config file: {config_path()}")
    print(f"  RAGIC_SERVER  : {cfg.get('RAGIC_SERVER', '(unset)')}")
    print(f"  RAGIC_ACCOUNT : {cfg.get('RAGIC_ACCOUNT', '(unset)')}")
    api_key = cfg.get("RAGIC_API_KEY")
    print(f"  RAGIC_API_KEY : {mask_key(api_key) if api_key else '(unset)'}")
    return 0


def cmd_clear() -> int:
    path = config_path()
    if not path.exists():
        print(f"No config at {path} — nothing to clear.")
        return 0
    confirm = input(f"Delete {path}? [y/N]: ").strip().lower()
    if confirm != "y":
        print("Aborted.")
        return 1
    path.unlink()
    print("Cleared.")
    return 0


def cmd_serve() -> int:
    from .server import main as run_server  # late import to keep CLI fast

    run_server()
    return 0


# ---------------------------------------------------------------------------
# Data commands helpers
# ---------------------------------------------------------------------------

def _make_client(config_override: str | None = None) -> RagicClient:
    """Load config and return an authenticated RagicClient."""
    if config_override:
        os.environ["RAGIC_MCP_CONFIG"] = config_override
    try:
        cfg = load_config()
    except ConfigError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)
    missing = [
        k for k in ("RAGIC_SERVER", "RAGIC_ACCOUNT", "RAGIC_API_KEY") if not cfg.get(k)
    ]
    if missing:
        print(
            "Missing credential(s): "
            + ", ".join(missing)
            + ". Run `ragic-mcp setup` or set the matching env var.",
            file=sys.stderr,
        )
        sys.exit(1)
    return RagicClient(cfg["RAGIC_SERVER"], cfg["RAGIC_ACCOUNT"], cfg["RAGIC_API_KEY"])


def _run_async(coro):
    """Run an async coroutine synchronously."""
    return asyncio.run(coro)


def _print_json(data) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _handle_ragic_error(e: RagicError) -> int:
    print(f"Ragic API error {e.status}: {e}", file=sys.stderr)
    if e.body:
        print(e.body, file=sys.stderr)
    return 1


_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _normalize_date(value: str) -> str:
    """Accept YYYY-MM-DD or YYYY/MM/DD, always return YYYY/MM/DD (Ragic format)."""
    return value.replace("-", "/")


def _build_date_where(date: str | None, since: str | None, until: str | None) -> list[dict]:
    """Turn --date/--since/--until into where conditions on createDate (field 105)."""
    conditions = []
    if date:
        d = _normalize_date(date)
        conditions.append({"field_id": "105", "op": "like", "value": d})
    if since:
        d = _normalize_date(since)
        conditions.append({"field_id": "105", "op": "gte", "value": d})
    if until:
        d = _normalize_date(until) + " 23:59:59"
        conditions.append({"field_id": "105", "op": "lte", "value": d})
    return conditions


def _parse_where(where_strs: list[str] | None) -> list[dict] | None:
    """Parse --where JSON strings into a list of dicts."""
    if not where_strs:
        return None
    result = []
    for s in where_strs:
        try:
            obj = json.loads(s)
        except json.JSONDecodeError as exc:
            print(f"Invalid --where JSON: {s!r} ({exc})", file=sys.stderr)
            sys.exit(2)
        if not isinstance(obj, dict) or not all(
            k in obj for k in ("field_id", "op")
        ):
            print(
                f"--where must be JSON object with field_id and op keys: {s!r}",
                file=sys.stderr,
            )
            sys.exit(2)
        result.append(obj)
    return result


# ---------------------------------------------------------------------------
# Data command implementations
# ---------------------------------------------------------------------------

def cmd_list_sheets(args) -> int:
    client = _make_client(args.config)
    try:
        data = _run_async(client.list_sheets())
        _print_json(data)
        return 0
    except RagicError as e:
        return _handle_ragic_error(e)


def cmd_list_records(args) -> int:
    client = _make_client(args.config)
    where = _parse_where(args.where)
    date_conditions = _build_date_where(
        getattr(args, "date", None),
        getattr(args, "since", None),
        getattr(args, "until", None),
    )
    if date_conditions:
        where = (where or []) + date_conditions
    try:
        data = _run_async(
            client.list_records(
                args.path,
                args.sheet_index,
                where=where,
                order=args.order,
                limit=args.limit,
                offset=args.offset,
                naming=args.naming,
                listing=args.listing,
                subtables=not args.no_subtables,
                info=args.info,
                approval=args.approval,
                history=args.history,
                ignore_mask=args.ignore_mask,
            )
        )
        _print_json(data)
        return 0
    except RagicError as e:
        return _handle_ragic_error(e)


def cmd_get_record(args) -> int:
    client = _make_client(args.config)
    try:
        data = _run_async(
            client.get_record(
                args.path,
                args.sheet_index,
                args.record_id,
                naming=args.naming,
                subtables=not args.no_subtables,
                info=args.info,
                approval=args.approval,
                history=args.history,
                ignore_mask=args.ignore_mask,
            )
        )
        _print_json(data)
        return 0
    except RagicError as e:
        return _handle_ragic_error(e)


def cmd_search(args) -> int:
    client = _make_client(args.config)
    try:
        data = _run_async(
            client.search(
                args.path,
                args.sheet_index,
                args.query,
                limit=args.limit,
                offset=args.offset,
                naming=args.naming,
            )
        )
        _print_json(data)
        return 0
    except RagicError as e:
        return _handle_ragic_error(e)


def cmd_filter_help(args) -> int:  # noqa: ARG001
    from .filter_doc import FILTER_HELP
    print(FILTER_HELP, end="")
    return 0


def cmd_create_record(args) -> int:
    try:
        fields = json.loads(args.fields_json)
    except json.JSONDecodeError as exc:
        print(f"Invalid fields JSON: {exc}", file=sys.stderr)
        return 2
    client = _make_client(args.config)
    try:
        data = _run_async(
            client.create_record(
                args.path,
                args.sheet_index,
                fields,
                do_formula=not args.no_formula,
                do_default_value=not args.no_default_value,
                do_link_load=args.do_link_load,
                do_workflow=not args.no_workflow,
                do_validation=args.do_validation,
                check_lock=args.check_lock,
                notification=not args.no_notification,
            )
        )
        _print_json(data)
        return 0
    except RagicError as e:
        return _handle_ragic_error(e)


def cmd_update_record(args) -> int:
    try:
        fields = json.loads(args.fields_json)
    except json.JSONDecodeError as exc:
        print(f"Invalid fields JSON: {exc}", file=sys.stderr)
        return 2
    client = _make_client(args.config)
    try:
        data = _run_async(
            client.update_record(
                args.path,
                args.sheet_index,
                args.record_id,
                fields,
                do_formula=not args.no_formula,
                do_default_value=args.do_default_value,
                do_link_load=args.do_link_load,
                do_workflow=not args.no_workflow,
                do_validation=args.do_validation,
                check_lock=not args.no_check_lock,
                notification=not args.no_notification,
            )
        )
        _print_json(data)
        return 0
    except RagicError as e:
        return _handle_ragic_error(e)


def cmd_delete_record(args) -> int:
    if not args.yes:
        print(
            "Destructive operation: pass --yes to confirm delete-record.",
            file=sys.stderr,
        )
        return 2
    client = _make_client(args.config)
    try:
        data = _run_async(client.delete_record(args.path, args.sheet_index, args.record_id))
        _print_json(data)
        return 0
    except RagicError as e:
        return _handle_ragic_error(e)


def cmd_approve(args) -> int:
    if not args.yes:
        print(
            "Destructive operation: pass --yes to confirm approve/reject.",
            file=sys.stderr,
        )
        return 2
    client = _make_client(args.config)
    try:
        data = _run_async(
            client.approve(
                args.path,
                args.sheet_index,
                args.record_id,
                action=args.action,
                comment=args.comment,
            )
        )
        _print_json(data)
        return 0
    except RagicError as e:
        return _handle_ragic_error(e)


def cmd_lock(args) -> int:
    client = _make_client(args.config)
    try:
        data = _run_async(client.lock(args.path, args.sheet_index, args.record_id))
        _print_json(data)
        return 0
    except RagicError as e:
        return _handle_ragic_error(e)


def cmd_unlock(args) -> int:
    client = _make_client(args.config)
    try:
        data = _run_async(client.lock(args.path, args.sheet_index, args.record_id, unlock=True))
        _print_json(data)
        return 0
    except RagicError as e:
        return _handle_ragic_error(e)


def _add_sheet_args(p) -> None:
    """Add path + sheet_index positional args (common to most data commands)."""
    p.add_argument("path", help="Sheet path (e.g. 'sales')")
    p.add_argument("sheet_index", help="Sheet index (e.g. '1')")


def _add_read_opts(p) -> None:
    """Add common read options."""
    p.add_argument("--naming", default="FNAME", help="Key format: FNAME (default) or EID")
    p.add_argument("--no-subtables", action="store_true", help="Drop subtable arrays")
    p.add_argument("--info", action="store_true", help="Include field metadata")
    p.add_argument("--approval", action="store_true", help="Include approval status")
    p.add_argument("--history", action="store_true", help="Include change history")
    p.add_argument("--ignore-mask", action="store_true", help="Bypass field masking")


def _add_write_opts(p) -> None:
    """Add common write options."""
    p.add_argument("--no-formula", action="store_true", help="Skip formula recalc")
    p.add_argument("--do-link-load", help="doLinkLoad: 'true' or 'first'")
    p.add_argument("--no-workflow", action="store_true", help="Skip workflow")
    p.add_argument("--do-validation", action="store_true", help="Enforce validation")
    p.add_argument("--no-notification", action="store_true", help="Suppress emails")


def main() -> int:
    prog_name = os.path.basename(sys.argv[0]) if sys.argv[0] else "ragic"
    parser = argparse.ArgumentParser(
        prog=prog_name,
        description=(
            "MCP server + data CLI for Ragic. "
            "Run with no args to serve over stdio."
        ),
    )
    parser.add_argument(
        "--config",
        metavar="PATH",
        help="Override config file path (default: ~/.config/ragic-mcp/config.json)",
    )
    sub = parser.add_subparsers(dest="cmd")

    # ---- credential management commands ----
    setup = sub.add_parser(
        "setup",
        help="Configure credentials (interactive editor flow by default; "
        "pass --server/--account/--api-key for non-interactive use, e.g. AI agents)",
    )
    setup.add_argument("--server", help="Ragic server hostname (must be *.ragic.com)")
    setup.add_argument("--account", help="Ragic account name")
    setup.add_argument("--api-key", dest="api_key", help="Ragic API key")

    sub.add_parser("show", help="Show current config (API key masked)")
    sub.add_parser("clear", help="Delete the local config file")
    sub.add_parser("serve", help="Run the MCP server (default)")

    # ---- data read commands ----
    p_ls = sub.add_parser("list-sheets", help="List all sheets the API key can see")
    p_ls.set_defaults(func=cmd_list_sheets)

    p_lr = sub.add_parser("list-records", help="List records from a sheet")
    _add_sheet_args(p_lr)
    p_lr.add_argument("--where", action="append", metavar="JSON",
                      help='Filter condition JSON, e.g. \'{"field_id":"1000001","op":"eq","value":"Acme"}\' (repeatable)')
    p_lr.add_argument("--date", metavar="YYYY-MM-DD",
                      help="Filter by createDate (single day, uses `like`)")
    p_lr.add_argument("--since", metavar="YYYY-MM-DD",
                      help="Filter createDate >= this date (combine with --until for range)")
    p_lr.add_argument("--until", metavar="YYYY-MM-DD",
                      help="Filter createDate <= this date 23:59:59")
    p_lr.add_argument("--order", help='Sort: "field_id,DESC" or "field_id,ASC"')
    p_lr.add_argument("--limit", type=int, default=100)
    p_lr.add_argument("--offset", type=int, default=0)
    p_lr.add_argument("--listing", action="store_true", help="Return listing-page fields only")
    _add_read_opts(p_lr)
    p_lr.set_defaults(func=cmd_list_records)

    p_gr = sub.add_parser("get-record", help="Get a single record by ID")
    _add_sheet_args(p_gr)
    p_gr.add_argument("record_id", help="Ragic record ID (_ragicId)")
    _add_read_opts(p_gr)
    p_gr.set_defaults(func=cmd_get_record)

    p_search = sub.add_parser("search", help="Full-text search a sheet")
    _add_sheet_args(p_search)
    p_search.add_argument("query", help="Search query string")
    p_search.add_argument("--limit", type=int, default=100)
    p_search.add_argument("--offset", type=int, default=0)
    p_search.add_argument("--naming", default="FNAME")
    p_search.set_defaults(func=cmd_search)

    p_fh = sub.add_parser("filter-help", help="Show filter/parameter cheatsheet")
    p_fh.set_defaults(func=cmd_filter_help)

    # ---- data write commands ----
    p_cr = sub.add_parser("create-record", help="Create a new record")
    _add_sheet_args(p_cr)
    p_cr.add_argument("fields_json", help='Fields as JSON object, e.g. \'{"2000123":"Acme"}\'')
    p_cr.add_argument("--no-default-value", action="store_true", help="Skip default value loading")
    _add_write_opts(p_cr)
    p_cr.set_defaults(func=cmd_create_record)

    p_ur = sub.add_parser("update-record", help="Update fields of an existing record")
    _add_sheet_args(p_ur)
    p_ur.add_argument("record_id", help="Ragic record ID (_ragicId)")
    p_ur.add_argument("fields_json", help='Fields to update as JSON object')
    p_ur.add_argument("--do-default-value", action="store_true", help="Load default values")
    p_ur.add_argument("--no-check-lock", action="store_true", help="Bypass lock check")
    _add_write_opts(p_ur)
    p_ur.set_defaults(func=cmd_update_record)

    p_dr = sub.add_parser("delete-record", help="Delete a record (requires --yes)")
    _add_sheet_args(p_dr)
    p_dr.add_argument("record_id", help="Ragic record ID (_ragicId)")
    p_dr.add_argument("--yes", action="store_true", help="Confirm destructive operation")
    p_dr.set_defaults(func=cmd_delete_record)

    p_ap = sub.add_parser("approve", help="Approve or reject a record (requires --yes)")
    _add_sheet_args(p_ap)
    p_ap.add_argument("record_id", help="Ragic record ID (_ragicId)")
    p_ap.add_argument("--action", default="approve", choices=["approve", "reject"])
    p_ap.add_argument("--comment", help="Optional approval comment")
    p_ap.add_argument("--yes", action="store_true", help="Confirm destructive operation")
    p_ap.set_defaults(func=cmd_approve)

    p_lk = sub.add_parser("lock", help="Lock a record")
    _add_sheet_args(p_lk)
    p_lk.add_argument("record_id", help="Ragic record ID (_ragicId)")
    p_lk.set_defaults(func=cmd_lock)

    p_ul = sub.add_parser("unlock", help="Unlock a record")
    _add_sheet_args(p_ul)
    p_ul.add_argument("record_id", help="Ragic record ID (_ragicId)")
    p_ul.set_defaults(func=cmd_unlock)

    args = parser.parse_args()
    cmd = args.cmd or "serve"

    # Data commands dispatched via func attribute set by set_defaults()
    if hasattr(args, "func"):
        return args.func(args)

    # Credential management + serve
    if cmd == "setup":
        return cmd_setup(args.server, args.account, args.api_key)
    if cmd == "show":
        return cmd_show()
    if cmd == "clear":
        return cmd_clear()
    # default / "serve"
    return cmd_serve()


if __name__ == "__main__":
    sys.exit(main())
