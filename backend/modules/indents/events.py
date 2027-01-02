"""Real-time WebSocket event hub for authorised Shared Indent workflow synchronisation."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from fastapi import WebSocket

from backend.core.helpers import is_admin, serialize_value, user_roles
from backend.modules.indents.permissions import (
    FINANCIAL_ROLES,
    MANUFACTURER_ROLES,
    PROCUREMENT_ROLES,
    TECHNICAL_ROLES,
)

logger = logging.getLogger("attha.api.indents.ws")


@dataclass
class _ClientConn:
    ws: WebSocket
    user_id: str
    mongo_id: str
    company_id: str | None
    roles: set[str]
    is_admin_user: bool


class IndentEventHub:
    """In-memory WebSocket broadcaster scoped strictly to authorised users."""

    def __init__(self) -> None:
        self._connections: list[_ClientConn] = []

    async def connect(self, ws: WebSocket, user: dict[str, Any]) -> _ClientConn:
        await ws.accept()
        conn = _ClientConn(
            ws=ws,
            user_id=str(user.get("user_id", "")),
            mongo_id=str(user["_id"]),
            company_id=str(user["company_id"]) if user.get("company_id") else None,
            roles=user_roles(user),
            is_admin_user=is_admin(user),
        )
        self._connections.append(conn)
        return conn

    def disconnect(self, conn: _ClientConn) -> None:
        if conn in self._connections:
            self._connections.remove(conn)

    def _is_authorised(self, conn: _ClientConn, event: dict[str, Any]) -> bool:
        if conn.is_admin_user or "auditor" in conn.roles or "security_officer" in conn.roles:
            return True
        principal_id = event.get("principal_id")
        if conn.mongo_id == event.get("owner_id") or (conn.company_id and conn.company_id == principal_id):
            return True
        if conn.user_id in set(event.get("target_user_ids") or []):
            return True
        ev_type = str(event.get("event", ""))
        if ev_type in {"indent.submitted", "indent.technical_approved", "indent.technical_rejected", "indent.returned"} and (conn.roles & TECHNICAL_ROLES):
            return True
        if ev_type in {"indent.technical_approved", "indent.financial_approved", "indent.financial_rejected"} and (conn.roles & FINANCIAL_ROLES):
            return True
        if ev_type in {"indent.financial_approved", "indent.final_approved", "indent.rfq_created"} and (conn.roles & PROCUREMENT_ROLES):
            return True
        if ev_type in {"indent.rfq_created", "indent.rfq_published", "indent.awarded", "indent.work_order_created", "indent.production_updated", "indent.quality_updated", "indent.delivered"}:
            invited = set(event.get("invited_vendor_ids") or [])
            if (conn.roles & MANUFACTURER_ROLES) and (conn.company_id in invited or conn.user_id in invited):
                return True
        return False

    async def broadcast(
        self,
        event_name: str,
        *,
        indent: dict[str, Any],
        actor_user_id: str | None = None,
        extra: dict[str, Any] | None = None,
        target_user_ids: list[str] | None = None,
        invited_vendor_ids: list[str] | None = None,
    ) -> None:
        if not self._connections:
            return
        payload = serialize_value({
            "event": event_name,
            "indent_id": indent.get("indent_id"),
            "indent_number": indent.get("indent_number"),
            "status": indent.get("status"),
            "current_stage": indent.get("current_stage") or indent.get("status"),
            "current_approver_role": indent.get("current_approver_role"),
            "principal_id": indent.get("principal_id"),
            "owner_id": indent.get("owner_id"),
            "actor_user_id": actor_user_id,
            "target_user_ids": target_user_ids or [],
            "invited_vendor_ids": invited_vendor_ids or [],
            **(extra or {}),
        })
        # Never broadcast internal remarks to manufacturers
        stale: list[_ClientConn] = []
        for conn in list(self._connections):
            if not self._is_authorised(conn, payload):
                continue
            outgoing = dict(payload)
            if (conn.roles & MANUFACTURER_ROLES) and not conn.is_admin_user:
                outgoing.pop("remarks", None)
                outgoing.pop("principal_id", None)
            try:
                await conn.ws.send_json(outgoing)
            except Exception:
                stale.append(conn)
        for conn in stale:
            self.disconnect(conn)


indent_ws_hub = IndentEventHub()
