"""Tests for the 11 data CLI subcommands.

Covers:
  1. argparse construction — all 11 subcommands are registered
  2. --yes guardrail — delete-record and approve exit 2 without --yes
  3. Mock client integration — at least 4 examples verifying arg pass-through
"""

from __future__ import annotations

import asyncio
import json
import sys
from unittest.mock import MagicMock, patch

import pytest

import ragic_mcp.cli as cli_module
from ragic_mcp.cli import main


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _run(*argv: str) -> int:
    """Run main() with the given argv and return the exit code."""
    with patch.object(sys, "argv", ["ragic-mcp", *argv]):
        try:
            return main()
        except SystemExit as exc:
            return int(exc.code) if exc.code is not None else 0


def _make_async_fn(return_value):
    """Return an async function that returns `return_value`."""
    async def _fn(*args, **kwargs):
        return return_value
    return _fn


def _build_mock_client(default_return=None):
    """Build a mock RagicClient where async methods return `default_return`."""
    if default_return is None:
        default_return = {"ok": True}
    mock = MagicMock()
    for method_name in (
        "list_sheets",
        "list_records",
        "get_record",
        "search",
        "create_record",
        "update_record",
        "delete_record",
        "approve",
        "lock",
    ):
        setattr(mock, method_name, _make_async_fn(default_return))
    return mock


# ---------------------------------------------------------------------------
# 1. argparse construction — all 11 subcommands
# ---------------------------------------------------------------------------

EXPECTED_SUBCOMMANDS = [
    "list-sheets",
    "list-records",
    "get-record",
    "search",
    "filter-help",
    "create-record",
    "update-record",
    "delete-record",
    "approve",
    "lock",
    "unlock",
]


@pytest.mark.parametrize("subcmd", EXPECTED_SUBCOMMANDS)
def test_subcommand_registered_in_help(subcmd: str, capsys):
    """Each data subcommand must appear in `ragic-mcp --help`."""
    with patch.object(sys, "argv", ["ragic-mcp", "--help"]):
        try:
            main()
        except SystemExit:
            pass
    out = capsys.readouterr().out
    assert subcmd in out, f"Subcommand '{subcmd}' not found in --help output"


def test_all_11_subcommands_present(capsys):
    """Verify all 11 data subcommands appear in --help."""
    with patch.object(sys, "argv", ["ragic-mcp", "--help"]):
        try:
            main()
        except SystemExit:
            pass
    out = capsys.readouterr().out
    missing = [s for s in EXPECTED_SUBCOMMANDS if s not in out]
    assert not missing, f"Missing subcommands in help: {missing}"


# ---------------------------------------------------------------------------
# 2. --yes guardrail
# ---------------------------------------------------------------------------

def test_delete_record_exits_2_without_yes():
    """delete-record must exit 2 and NOT call the client when --yes is absent."""
    mock_client = _build_mock_client()
    calls = []

    async def spy_delete(path, sheet_index, record_id):
        calls.append((path, sheet_index, record_id))
        return {"status": "ok"}

    mock_client.delete_record = spy_delete

    with patch.object(cli_module, "_make_client", return_value=mock_client):
        code = _run("delete-record", "sales", "1", "42")

    assert code == 2, f"Expected exit 2, got {code}"
    assert len(calls) == 0, "delete_record should NOT have been called"


def test_delete_record_no_yes_message(capsys):
    """delete-record without --yes should print a warning to stderr."""
    mock_client = _build_mock_client()
    with patch.object(cli_module, "_make_client", return_value=mock_client):
        _run("delete-record", "sales", "1", "42")
    err = capsys.readouterr().err
    assert any(word in err.lower() for word in ("yes", "confirm", "destructive"))


def test_approve_exits_2_without_yes():
    """approve must exit 2 and NOT call the client when --yes is absent."""
    mock_client = _build_mock_client()
    calls = []

    async def spy_approve(path, sheet_index, record_id, **kwargs):
        calls.append(record_id)
        return {"status": "ok"}

    mock_client.approve = spy_approve

    with patch.object(cli_module, "_make_client", return_value=mock_client):
        code = _run("approve", "sales", "1", "42")

    assert code == 2, f"Expected exit 2, got {code}"
    assert len(calls) == 0, "approve should NOT have been called"


def test_approve_action_reject_still_exits_2_without_yes():
    """approve --action reject still exits 2 without --yes."""
    mock_client = _build_mock_client()
    calls = []

    async def spy_approve(path, sheet_index, record_id, **kwargs):
        calls.append(record_id)
        return {"status": "ok"}

    mock_client.approve = spy_approve

    with patch.object(cli_module, "_make_client", return_value=mock_client):
        code = _run("approve", "sales", "1", "42", "--action", "reject")

    assert code == 2
    assert len(calls) == 0


# ---------------------------------------------------------------------------
# 3. Mock client integration — argument pass-through
# ---------------------------------------------------------------------------

def test_list_records_passes_limit_and_naming(capsys):
    """list-records --limit 3 --naming EID should reach client with correct args."""
    captured = {}

    async def spy_list_records(path, sheet_index, **kwargs):
        captured.update({"path": path, "sheet_index": sheet_index, **kwargs})
        return {"42": {"_ragicId": 42, "name": "Acme"}}

    mock_client = _build_mock_client()
    mock_client.list_records = spy_list_records

    with patch.object(cli_module, "_make_client", return_value=mock_client):
        code = _run("list-records", "sales", "1", "--limit", "3", "--naming", "EID", "--listing")

    assert code == 0
    assert captured.get("path") == "sales"
    assert captured.get("sheet_index") == "1"
    assert captured.get("limit") == 3
    assert captured.get("naming") == "EID"
    assert captured.get("listing") is True
    out = capsys.readouterr().out
    parsed = json.loads(out)
    assert "42" in parsed


def test_search_passes_query_and_limit(capsys):
    """search should forward query and --limit to client.search."""
    captured = {}

    async def spy_search(path, sheet_index, query, **kwargs):
        captured["query"] = query
        captured["limit"] = kwargs.get("limit")
        return {}

    mock_client = _build_mock_client()
    mock_client.search = spy_search

    with patch.object(cli_module, "_make_client", return_value=mock_client):
        code = _run("search", "sales", "1", "hello world", "--limit", "10")

    assert code == 0
    assert captured.get("query") == "hello world"
    assert captured.get("limit") == 10


def test_get_record_passes_record_id(capsys):
    """get-record should forward record_id and return JSON to stdout."""
    async def spy_get_record(path, sheet_index, record_id, **kwargs):
        return {"_ragicId": int(record_id), "fieldA": "value"}

    mock_client = _build_mock_client()
    mock_client.get_record = spy_get_record

    with patch.object(cli_module, "_make_client", return_value=mock_client):
        code = _run("get-record", "sales", "1", "99")

    assert code == 0
    out = capsys.readouterr().out
    parsed = json.loads(out)
    assert parsed["_ragicId"] == 99
    assert parsed["fieldA"] == "value"


def test_delete_record_with_yes_calls_client(capsys):
    """delete-record --yes should call client.delete_record and return JSON."""
    captured = {}

    async def spy_delete(path, sheet_index, record_id):
        captured["record_id"] = record_id
        return {"status": "ok"}

    mock_client = _build_mock_client()
    mock_client.delete_record = spy_delete

    with patch.object(cli_module, "_make_client", return_value=mock_client):
        code = _run("delete-record", "sales", "1", "7", "--yes")

    assert code == 0
    assert captured.get("record_id") == "7"
    out = capsys.readouterr().out
    assert json.loads(out)["status"] == "ok"


def test_filter_help_outputs_cheatsheet(capsys):
    """filter-help should print the FILTER_HELP cheatsheet to stdout."""
    code = _run("filter-help")
    assert code == 0
    out = capsys.readouterr().out
    assert "where" in out.lower()
    assert "ragic" in out.lower()


def test_list_sheets_calls_client(capsys):
    """list-sheets should call client.list_sheets and print JSON."""
    tree = {"tabs": [{"name": "Sales", "sheets": {}}]}

    async def spy_list_sheets():
        return tree

    mock_client = _build_mock_client()
    mock_client.list_sheets = spy_list_sheets

    with patch.object(cli_module, "_make_client", return_value=mock_client):
        code = _run("list-sheets")

    assert code == 0
    out = capsys.readouterr().out
    parsed = json.loads(out)
    assert "tabs" in parsed
