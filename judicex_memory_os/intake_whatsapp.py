"""Send a fictional intake report through the local WhatsApp MCP daemon."""

import json
import re
from contextlib import contextmanager, suppress
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory


def whatsapp_recipient(value):
    if not value:
        return ""
    if not re.fullmatch(r"[1-9]\d{6,14}@s\.whatsapp\.net", value):
        raise ValueError("JUDICEX_INTAKE_WHATSAPP_TO must be your direct WhatsApp JID.")
    return value


def _request(method, headers, body=None, *, timeout=5):
    connection = HTTPConnection("127.0.0.1", 8787, timeout=timeout)
    try:
        connection.request(method, "/mcp", json.dumps(body).encode() if body is not None else None, headers)
        response = connection.getresponse()
        if response.status >= 400:
            raise OSError("WhatsApp MCP request failed.")
        raw = response.read()
        return response.headers, json.loads(raw) if raw else {}
    finally:
        connection.close()


@contextmanager
def _session():
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    response, body = _request("POST", headers, {
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26", "capabilities": {},
            "clientInfo": {"name": "judicex-intake", "version": "1"},
        },
    })
    if not response.get("Mcp-Session-Id") or not body.get("result"):
        raise OSError("WhatsApp MCP session could not initialize.")
    headers["Mcp-Session-Id"] = response["Mcp-Session-Id"]
    headers["MCP-Protocol-Version"] = body["result"]["protocolVersion"]
    try:
        _request("POST", headers, {"jsonrpc": "2.0", "method": "notifications/initialized"})
        yield headers
    finally:
        with suppress(OSError, HTTPException, ValueError):
            _request("DELETE", headers)


def _tool(headers, name, arguments, *, timeout=5):
    _, body = _request("POST", headers, {
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }, timeout=timeout)
    return body.get("result", {}).get("structuredContent", {})


_TRANSPORT_ERRORS = (OSError, HTTPException, ValueError, KeyError)


def send_intake_report(recipient, room_id, content):
    """Return the bridge state. Never replay a send with an uncertain outcome."""
    request_id = f"judicex-farm-intake-{room_id}"
    uploads = Path.home() / ".whatsapp-mcp" / "transfers" / "uploads"
    try:
        with _session() as session, TemporaryDirectory(prefix="judicex-", dir=uploads) as directory:
            report = Path(directory) / "judicex-farm-intake.txt"
            report.write_text(content, encoding="utf-8")
            result = {}
            try:
                result = _tool(session, "whatsapp_send_file", {
                    "chat_id": recipient, "request_id": request_id, "path": str(report),
                    "kind": "document", "mimetype": "text/plain",
                    "caption": "Judicex farm demo · fictional intake draft and consultation details",
                }, timeout=65)
                if result.get("ok"):
                    return result["data"]["state"]
            except _TRANSPORT_ERRORS:
                pass
            try:
                operation = _tool(session, "whatsapp_get_operation", {"request_id": request_id})
                if operation.get("ok"):
                    return operation["data"]["state"]
                if (result.get("error") or {}).get("code") in {"SOCKET_NOT_READY", "NOT_CONNECTED"}:
                    return "failed"
            except _TRANSPORT_ERRORS:
                pass
            return "unknown"
    except _TRANSPORT_ERRORS:
        return "failed"
