"""Command-line entry: `ragic-mcp [setup|show|clear|serve]`.

`serve` (default) launches the MCP server over stdio.
`setup` / `show` / `clear` manage local credentials at ~/.config/ragic-mcp/config.json.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import stat
import subprocess
import sys

from .config import config_path, load_config, mask_key, save_config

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
    cfg = load_config()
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


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="ragic-mcp",
        description="MCP server for Ragic. Run with no args to serve over stdio.",
    )
    sub = parser.add_subparsers(dest="cmd")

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

    args = parser.parse_args()
    cmd = args.cmd or "serve"
    if cmd == "setup":
        return cmd_setup(args.server, args.account, args.api_key)
    return {
        "show": cmd_show,
        "clear": cmd_clear,
        "serve": cmd_serve,
    }[cmd]()


if __name__ == "__main__":
    sys.exit(main())
