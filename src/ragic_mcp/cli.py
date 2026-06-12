"""Command-line entry: `ragic-mcp [setup|show|clear|serve]`.

`serve` (default) launches the MCP server over stdio.
`setup` / `show` / `clear` manage local credentials at ~/.config/ragic-mcp/config.json.
"""

from __future__ import annotations

import argparse
import getpass
import re
import sys

from .config import config_path, load_config, mask_key, save_config

_RAGIC_HOST_RE = re.compile(r"^[a-z0-9-]+\.ragic\.com$", re.IGNORECASE)

_DEFAULT_SERVER = "www.ragic.com"
_KNOWN_SERVERS = ("www.ragic.com", "na3.ragic.com", "ap5.ragic.com", "eu2.ragic.com")


def _prompt(label: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    raw = input(f"{label}{suffix}: ").strip()
    return raw or default


def cmd_setup() -> int:
    print("Ragic MCP setup")
    print(f"Config target: {config_path()}")
    print(f"Known Ragic hosts: {', '.join(_KNOWN_SERVERS)}")
    print()

    server = _prompt("Ragic server hostname", _DEFAULT_SERVER)
    if not _RAGIC_HOST_RE.match(server):
        print(
            f"  ! refusing {server!r}: must be a *.ragic.com host",
            file=sys.stderr,
        )
        return 2

    account = _prompt("Account name (segment after the host in your sheet URL)")
    if not account:
        print("  ! account is required", file=sys.stderr)
        return 2

    api_key = getpass.getpass("API key (input hidden): ").strip()
    if not api_key:
        print("  ! api key is required", file=sys.stderr)
        return 2

    path = save_config(server, account, api_key)
    print()
    print(f"Saved to {path} (permission 0600).")
    print("Restart your MCP client (Claude Desktop / Claude Code) to pick it up.")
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
    sub.add_parser("setup", help="Interactive credential setup (hidden API key input)")
    sub.add_parser("show", help="Show current config (API key masked)")
    sub.add_parser("clear", help="Delete the local config file")
    sub.add_parser("serve", help="Run the MCP server (default)")

    args = parser.parse_args()
    cmd = args.cmd or "serve"
    return {
        "setup": cmd_setup,
        "show": cmd_show,
        "clear": cmd_clear,
        "serve": cmd_serve,
    }[cmd]()


if __name__ == "__main__":
    sys.exit(main())
