"""MCP server exposing the Ragic HTTP API as tools."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from .client import RagicClient, RagicError
from .config import ConfigError, load_config
from .filter_doc import FILTER_HELP

mcp = FastMCP("ragic")

_client: RagicClient | None = None


def _get_client() -> RagicClient:
    global _client
    if _client is not None:
        return _client
    try:
        cfg = load_config()
    except ConfigError as e:
        raise RuntimeError(str(e)) from e
    missing = [
        k for k in ("RAGIC_SERVER", "RAGIC_ACCOUNT", "RAGIC_API_KEY") if not cfg.get(k)
    ]
    if missing:
        raise RuntimeError(
            "Missing credential(s): "
            + ", ".join(missing)
            + ". Run `ragic-mcp setup` or set the matching env var."
        )
    _client = RagicClient(
        cfg["RAGIC_SERVER"], cfg["RAGIC_ACCOUNT"], cfg["RAGIC_API_KEY"]
    )
    return _client


def _run(coro):
    """Wrap RagicError into a structured dict so MCP clients see a clear msg."""
    try:
        return coro
    except RagicError as e:
        return {"error": str(e), "status": e.status, "body": e.body}


# ----- read tools --------------------------------------------------------


@mcp.tool()
async def ragic_list_sheets() -> Any:
    """List every sheet the configured API key can see, grouped by tab.

    Returns a tree: account -> tabs (path like "/sales") -> sheets
    (key = sheet_index, value = {name, type, seq}). Use this as the FIRST
    call when the user asks about a sheet by Chinese name — find it in the
    tree, then use the matching path & sheet_index for subsequent tools.

    No arguments. The user doesn't need to paste a URL anymore.
    """
    try:
        return await _get_client().list_sheets()
    except RagicError as e:
        return {"error": str(e), "status": e.status, "body": e.body}


@mcp.tool()
async def ragic_list_records(
    path: str,
    sheet_index: str,
    where: list[dict[str, Any]] | None = None,
    order: str | None = None,
    limit: int = 100,
    offset: int = 0,
    naming: str = "FNAME",
    listing: bool = False,
    subtables: bool = True,
    info: bool = False,
    approval: bool = False,
    history: bool = False,
    ignore_mask: bool = False,
) -> Any:
    """Read records from a Ragic sheet.

    `path` and `sheet_index` come from the sheet URL
    https://{server}/{account}/<path>/<sheet_index> — e.g. for
    https://www.ragic.com/demo/sales/1 use path="sales", sheet_index="1".

    `where` is a list of filter conditions. Each is an object:
        {"field_id": "<numeric id>", "op": "<operator>", "value": "<string>"}
    Operators: eq, like, regex, gte, lte, gt, lt, eqeq.
    Same field with multiple eq/like/regex = OR; gte+lte on same field = AND
    range; conditions on different fields = AND. Set value to "" to match
    empty cells. Dates use yyyy/MM/dd.

    Call ragic_filter_help() for the full cheatsheet including system field IDs.
    """
    try:
        return await _get_client().list_records(
            path,
            sheet_index,
            where=where,
            order=order,
            limit=limit,
            offset=offset,
            naming=naming,
            listing=listing,
            subtables=subtables,
            info=info,
            approval=approval,
            history=history,
            ignore_mask=ignore_mask,
        )
    except RagicError as e:
        return {"error": str(e), "status": e.status, "body": e.body}


@mcp.tool()
async def ragic_get_record(
    path: str,
    sheet_index: str,
    record_id: str,
    naming: str = "FNAME",
    subtables: bool = True,
    info: bool = False,
    approval: bool = False,
    history: bool = False,
    ignore_mask: bool = False,
) -> Any:
    """Read one record by its Ragic node id (`_ragicId` in list responses)."""
    try:
        return await _get_client().get_record(
            path,
            sheet_index,
            record_id,
            naming=naming,
            subtables=subtables,
            info=info,
            approval=approval,
            history=history,
            ignore_mask=ignore_mask,
        )
    except RagicError as e:
        return {"error": str(e), "status": e.status, "body": e.body}


@mcp.tool()
async def ragic_search(
    path: str,
    sheet_index: str,
    query: str,
    limit: int = 100,
    offset: int = 0,
    naming: str = "FNAME",
) -> Any:
    """Full-text search a sheet (Ragic `fts` parameter)."""
    try:
        return await _get_client().search(
            path,
            sheet_index,
            query,
            limit=limit,
            offset=offset,
            naming=naming,
        )
    except RagicError as e:
        return {"error": str(e), "status": e.status, "body": e.body}


# ----- write tools -------------------------------------------------------


@mcp.tool()
async def ragic_create_record(
    path: str,
    sheet_index: str,
    fields: dict[str, Any],
    do_formula: bool = True,
    do_default_value: bool = True,
    do_link_load: str | None = None,
    do_workflow: bool = True,
    do_validation: bool = False,
    check_lock: bool = False,
    notification: bool = True,
) -> Any:
    """Create a new record. `fields` keys are numeric field IDs as strings.

    For subtables include `_subtable_<fieldId>` with negative-keyed rows.
    See ragic_filter_help() for the subtable format and write parameters.

    Requires an API key with write permission; otherwise Ragic returns 401.
    """
    try:
        return await _get_client().create_record(
            path,
            sheet_index,
            fields,
            do_formula=do_formula,
            do_default_value=do_default_value,
            do_link_load=do_link_load,
            do_workflow=do_workflow,
            do_validation=do_validation,
            check_lock=check_lock,
            notification=notification,
        )
    except RagicError as e:
        return {"error": str(e), "status": e.status, "body": e.body}


@mcp.tool()
async def ragic_update_record(
    path: str,
    sheet_index: str,
    record_id: str,
    fields: dict[str, Any],
    do_formula: bool = True,
    do_default_value: bool = False,
    do_link_load: str | None = None,
    do_workflow: bool = True,
    do_validation: bool = False,
    check_lock: bool = True,
    notification: bool = True,
) -> Any:
    """Update fields of an existing record. Only the provided fields change.

    `check_lock` defaults to true so a locked record will not be overwritten
    silently. Set to false to bypass (use with care).
    """
    try:
        return await _get_client().update_record(
            path,
            sheet_index,
            record_id,
            fields,
            do_formula=do_formula,
            do_default_value=do_default_value,
            do_link_load=do_link_load,
            do_workflow=do_workflow,
            do_validation=do_validation,
            check_lock=check_lock,
            notification=notification,
        )
    except RagicError as e:
        return {"error": str(e), "status": e.status, "body": e.body}


@mcp.tool()
async def ragic_delete_record(
    path: str,
    sheet_index: str,
    record_id: str,
) -> Any:
    """Delete a record. Ragic does not support batch delete via this endpoint."""
    try:
        return await _get_client().delete_record(path, sheet_index, record_id)
    except RagicError as e:
        return {"error": str(e), "status": e.status, "body": e.body}


# ----- approval / lock ---------------------------------------------------


@mcp.tool()
async def ragic_approve(
    path: str,
    sheet_index: str,
    record_id: str,
    action: str = "approve",
    comment: str | None = None,
) -> Any:
    """Approve or reject a record awaiting approval.

    `action` must be "approve" or "reject". `comment` is optional response text.
    """
    try:
        return await _get_client().approve(
            path, sheet_index, record_id, action=action, comment=comment
        )
    except RagicError as e:
        return {"error": str(e), "status": e.status, "body": e.body}


@mcp.tool()
async def ragic_lock(
    path: str,
    sheet_index: str,
    record_id: str,
) -> Any:
    """Lock a record to prevent further edits."""
    try:
        return await _get_client().lock(path, sheet_index, record_id)
    except RagicError as e:
        return {"error": str(e), "status": e.status, "body": e.body}


@mcp.tool()
async def ragic_unlock(
    path: str,
    sheet_index: str,
    record_id: str,
) -> Any:
    """Unlock a previously locked record."""
    try:
        return await _get_client().lock(path, sheet_index, record_id, unlock=True)
    except RagicError as e:
        return {"error": str(e), "status": e.status, "body": e.body}


# ----- utility -----------------------------------------------------------


@mcp.tool()
def ragic_filter_help() -> str:
    """Return the Ragic filter / write-parameter cheatsheet.

    Read this once at the start of a Ragic task to understand the `where`
    syntax, system field IDs, subtable write format, and rate limits.
    """
    return FILTER_HELP


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
