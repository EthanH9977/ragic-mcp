"""Tests for load_config: fail loudly on unusable existing files."""

from __future__ import annotations

import json

import pytest

from ragic_mcp.config import ConfigError, load_config


def test_valid_config_loads(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "RAGIC_SERVER": "ap5.ragic.com",
                "RAGIC_ACCOUNT": "acct",
                "RAGIC_API_KEY": "key123",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("RAGIC_MCP_CONFIG", str(path))
    monkeypatch.delenv("RAGIC_SERVER", raising=False)
    monkeypatch.delenv("RAGIC_ACCOUNT", raising=False)
    monkeypatch.delenv("RAGIC_API_KEY", raising=False)
    cfg = load_config()
    assert cfg["RAGIC_SERVER"] == "ap5.ragic.com"
    assert cfg["RAGIC_ACCOUNT"] == "acct"
    assert cfg["RAGIC_API_KEY"] == "key123"


def test_missing_file_returns_empty(tmp_path, monkeypatch):
    path = tmp_path / "missing.json"
    monkeypatch.setenv("RAGIC_MCP_CONFIG", str(path))
    monkeypatch.delenv("RAGIC_SERVER", raising=False)
    monkeypatch.delenv("RAGIC_ACCOUNT", raising=False)
    monkeypatch.delenv("RAGIC_API_KEY", raising=False)
    cfg = load_config()
    assert cfg == {}


def test_truncated_json_raises_with_path(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    path.write_text('{"RAGIC_SERVER": "ap5.ragic.com"', encoding="utf-8")
    monkeypatch.setenv("RAGIC_MCP_CONFIG", str(path))
    with pytest.raises(ConfigError) as exc:
        load_config()
    assert str(path.resolve()) in str(exc.value)


def test_top_level_array_raises(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    path.write_text("[]", encoding="utf-8")
    monkeypatch.setenv("RAGIC_MCP_CONFIG", str(path))
    with pytest.raises(ConfigError):
        load_config()


def test_env_overrides_file(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "RAGIC_SERVER": "from-file.ragic.com",
                "RAGIC_ACCOUNT": "file-acct",
                "RAGIC_API_KEY": "file-key",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("RAGIC_MCP_CONFIG", str(path))
    monkeypatch.setenv("RAGIC_SERVER", "from-env.ragic.com")
    monkeypatch.delenv("RAGIC_ACCOUNT", raising=False)
    monkeypatch.delenv("RAGIC_API_KEY", raising=False)
    cfg = load_config()
    assert cfg["RAGIC_SERVER"] == "from-env.ragic.com"
    assert cfg["RAGIC_ACCOUNT"] == "file-acct"
    assert cfg["RAGIC_API_KEY"] == "file-key"
