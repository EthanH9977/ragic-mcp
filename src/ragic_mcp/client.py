"""Async HTTP client for Ragic API.

Mirrors the Ragic HTTP API surface so the MCP layer stays thin. Each method
returns the parsed JSON body, or a small dict for endpoints that respond with
no body.
"""

from __future__ import annotations

import re
from typing import Any

import httpx

# Only let HTTP requests fly to ragic.com hosts. Setup also validates this,
# but we double-check at request time so a misconfigured file can't leak the
# Authorization header to an arbitrary host.
_RAGIC_HOST_RE = re.compile(r"^[a-z0-9-]+\.ragic\.com$", re.IGNORECASE)


class RagicError(RuntimeError):
    def __init__(self, status: int, message: str, body: str = ""):
        super().__init__(f"Ragic API {status}: {message}")
        self.status = status
        self.body = body


def _normalize(s: str) -> str:
    return s.strip().strip("/")


class RagicClient:
    def __init__(
        self,
        server: str,
        account: str,
        api_key: str,
        *,
        timeout: float = 30.0,
    ):
        server_clean = _normalize(server)
        if not _RAGIC_HOST_RE.match(server_clean):
            raise ValueError(
                f"Refusing to use server {server_clean!r}: must be a *.ragic.com host"
            )
        self.server = server_clean
        self.account = _normalize(account)
        self.timeout = timeout
        self._headers = {"Authorization": f"Basic {api_key}"}

    def _url(
        self,
        path: str,
        sheet_index: int | str,
        record_id: int | str | None = None,
    ) -> str:
        url = f"https://{self.server}/{self.account}/{_normalize(path)}/{sheet_index}"
        if record_id is not None:
            url += f"/{record_id}"
        return url

    @staticmethod
    def _base_params() -> list[tuple[str, str]]:
        return [("api", ""), ("v", "3")]

    async def _request(
        self,
        method: str,
        url: str,
        *,
        params: list[tuple[str, str]] | None = None,
        json: Any = None,
    ) -> Any:
        async with httpx.AsyncClient(
            timeout=self.timeout, follow_redirects=False
        ) as client:
            resp = await client.request(
                method,
                url,
                params=params,
                json=json,
                headers=self._headers,
            )
        if resp.status_code >= 400:
            raise RagicError(resp.status_code, resp.reason_phrase, resp.text[:500])
        if not resp.text:
            return {"status": "ok"}
        try:
            data = resp.json()
        except ValueError:
            return {"raw": resp.text}
        # Ragic returns HTTP 200 with body {"status":"ERROR","msg":...,"code":...}
        # on permission / validation failures — surface as RagicError.
        if isinstance(data, dict) and data.get("status") == "ERROR":
            raise RagicError(
                resp.status_code,
                str(data.get("msg") or "Ragic error"),
                str(data.get("code") or ""),
            )
        return data

    # ----- read ----------------------------------------------------------

    async def list_sheets(self) -> Any:
        """Return the account's sheet tree (tabs + sheets the API user can see)."""
        url = f"https://{self.server}/{self.account}/"
        return await self._request("GET", url, params=[("api", "")])

    async def list_records(
        self,
        path: str,
        sheet_index: int | str,
        *,
        where: list[dict[str, Any]] | None = None,
        order: str | None = None,
        limit: int = 100,
        offset: int = 0,
        naming: str = "FNAME",
        listing: bool = False,
        subtables: bool = True,
        fts: str | None = None,
        info: bool = False,
        approval: bool = False,
        history: bool = False,
        ignore_mask: bool = False,
    ) -> Any:
        params = self._base_params()
        params += [
            ("naming", naming),
            ("limit", str(limit)),
            ("offset", str(offset)),
        ]
        if listing:
            params.append(("listing", "true"))
        if not subtables:
            params.append(("subtables", "0"))
        if order:
            params.append(("order", order))
        if fts:
            params.append(("fts", fts))
        if info:
            params.append(("info", "true"))
        if approval:
            params.append(("approval", "true"))
        if history:
            params.append(("history", "true"))
        if ignore_mask:
            params.append(("ignoreMask", "true"))
        for w in where or []:
            field_id = str(w["field_id"])
            op = str(w["op"])
            value = "" if w.get("value") is None else str(w["value"])
            params.append(("where", f"{field_id},{op},{value}"))
        return await self._request("GET", self._url(path, sheet_index), params=params)

    async def get_record(
        self,
        path: str,
        sheet_index: int | str,
        record_id: int | str,
        *,
        naming: str = "FNAME",
        subtables: bool = True,
        info: bool = False,
        approval: bool = False,
        history: bool = False,
        ignore_mask: bool = False,
    ) -> Any:
        params = self._base_params() + [("naming", naming)]
        if not subtables:
            params.append(("subtables", "0"))
        if info:
            params.append(("info", "true"))
        if approval:
            params.append(("approval", "true"))
        if history:
            params.append(("history", "true"))
        if ignore_mask:
            params.append(("ignoreMask", "true"))
        data = await self._request(
            "GET", self._url(path, sheet_index, record_id), params=params
        )
        # Ragic wraps single-record responses as {<id>: {...}} — unwrap for clarity.
        if isinstance(data, dict) and len(data) == 1:
            inner = next(iter(data.values()))
            if isinstance(inner, dict) and "_ragicId" in inner:
                return inner
        return data

    async def search(
        self,
        path: str,
        sheet_index: int | str,
        query: str,
        *,
        limit: int = 100,
        offset: int = 0,
        naming: str = "FNAME",
    ) -> Any:
        return await self.list_records(
            path,
            sheet_index,
            limit=limit,
            offset=offset,
            naming=naming,
            fts=query,
        )

    # ----- write ---------------------------------------------------------

    @staticmethod
    def _write_params(
        do_formula: bool,
        do_default_value: bool,
        do_link_load: str | None,
        do_workflow: bool,
        do_validation: bool,
        check_lock: bool,
        notification: bool,
    ) -> list[tuple[str, str]]:
        params: list[tuple[str, str]] = [("api", "")]
        if do_formula:
            params.append(("doFormula", "true"))
        if do_default_value:
            params.append(("doDefaultValue", "true"))
        if do_link_load:
            params.append(("doLinkLoad", do_link_load))
        if not do_workflow:
            params.append(("doWorkflow", "false"))
        if do_validation:
            params.append(("doValidation", "true"))
        if check_lock:
            params.append(("checkLock", "true"))
        if not notification:
            params.append(("notification", "false"))
        return params

    async def create_record(
        self,
        path: str,
        sheet_index: int | str,
        fields: dict[str, Any],
        *,
        do_formula: bool = True,
        do_default_value: bool = True,
        do_link_load: str | None = None,
        do_workflow: bool = True,
        do_validation: bool = False,
        check_lock: bool = False,
        notification: bool = True,
    ) -> Any:
        params = self._write_params(
            do_formula,
            do_default_value,
            do_link_load,
            do_workflow,
            do_validation,
            check_lock,
            notification,
        )
        return await self._request(
            "POST", self._url(path, sheet_index), params=params, json=fields
        )

    async def update_record(
        self,
        path: str,
        sheet_index: int | str,
        record_id: int | str,
        fields: dict[str, Any],
        *,
        do_formula: bool = True,
        do_default_value: bool = False,
        do_link_load: str | None = None,
        do_workflow: bool = True,
        do_validation: bool = False,
        check_lock: bool = True,
        notification: bool = True,
    ) -> Any:
        params = self._write_params(
            do_formula,
            do_default_value,
            do_link_load,
            do_workflow,
            do_validation,
            check_lock,
            notification,
        )
        return await self._request(
            "POST",
            self._url(path, sheet_index, record_id),
            params=params,
            json=fields,
        )

    async def delete_record(
        self,
        path: str,
        sheet_index: int | str,
        record_id: int | str,
    ) -> Any:
        return await self._request(
            "DELETE",
            self._url(path, sheet_index, record_id),
            params=[("api", "")],
        )

    async def approve(
        self,
        path: str,
        sheet_index: int | str,
        record_id: int | str,
        *,
        action: str = "approve",
        comment: str | None = None,
    ) -> Any:
        if action not in {"approve", "reject"}:
            raise ValueError("action must be 'approve' or 'reject'")
        params = [("api", ""), ("action", action)]
        body = {"comment": comment} if comment else None
        return await self._request(
            "POST",
            self._url(path, sheet_index, record_id),
            params=params,
            json=body,
        )

    async def lock(
        self,
        path: str,
        sheet_index: int | str,
        record_id: int | str,
        *,
        unlock: bool = False,
    ) -> Any:
        params = [("api", ""), ("unlock" if unlock else "lock", "")]
        return await self._request(
            "POST", self._url(path, sheet_index, record_id), params=params
        )
