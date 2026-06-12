"""Credential resolution: env var > config file.

Config file lives at $RAGIC_MCP_CONFIG (if set) else ~/.config/ragic-mcp/config.json
and is created with permission 0600 by the `ragic-mcp setup` command.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import TypedDict


class Config(TypedDict, total=False):
    RAGIC_SERVER: str
    RAGIC_ACCOUNT: str
    RAGIC_API_KEY: str


def config_path() -> Path:
    override = os.environ.get("RAGIC_MCP_CONFIG")
    if override:
        return Path(override).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "ragic-mcp" / "config.json"


def load_config() -> Config:
    cfg: Config = {}
    path = config_path()
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for k in ("RAGIC_SERVER", "RAGIC_ACCOUNT", "RAGIC_API_KEY"):
                    v = data.get(k)
                    if isinstance(v, str) and v:
                        cfg[k] = v  # type: ignore[literal-required]
        except (OSError, ValueError):
            pass
    # env var overrides file
    for k in ("RAGIC_SERVER", "RAGIC_ACCOUNT", "RAGIC_API_KEY"):
        v = os.environ.get(k)
        if v:
            cfg[k] = v  # type: ignore[literal-required]
    return cfg


def save_config(server: str, account: str, api_key: str) -> Path:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "RAGIC_SERVER": server,
                "RAGIC_ACCOUNT": account,
                "RAGIC_API_KEY": api_key,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    # 0600: owner read/write only
    path.chmod(stat.S_IRUSR | stat.S_IWUSR)
    return path


def mask_key(key: str) -> str:
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:4]}…{key[-4:]} ({len(key)} chars)"
