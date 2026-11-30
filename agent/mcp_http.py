"""Localhost MCP over SSE — fallback when OpenCode local stdio never writes stdin (Windows).

Tools match mcp_stdio / mcp_server. Start: python -m agent.mcp_http
"""

from __future__ import annotations

import asyncio
import json
import uuid

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from agent.data_paths import agent_data_dir, ensure_data_layout
from agent.mcp_server import TOOLS, _handle

SESSIONS: dict[str, asyncio.Queue] = {}


async def handle_sse(request: Request) -> StreamingResponse:
    ensure_data_layout()
    session_id = uuid.uuid4().hex
    queue: asyncio.Queue = asyncio.Queue()
    SESSIONS[session_id] = queue

    async def event_gen():
        endpoint = f"/messages?sessionId={session_id}"
        yield f"event: endpoint\ndata: {endpoint}\n\n"
        try:
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if item is None:
                    break
                payload = json.dumps(item, ensure_ascii=False)
                yield f"event: message\ndata: {payload}\n\n"
        finally:
            SESSIONS.pop(session_id, None)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


async def handle_messages(request: Request) -> Response:
    session_id = request.query_params.get("sessionId") or ""
    queue = SESSIONS.get(session_id)
    if queue is None:
        return JSONResponse({"error": "unknown session"}, status_code=404)
    try:
        msg = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse({"error": "invalid json"}, status_code=400)
    if not isinstance(msg, dict):
        return JSONResponse({"error": "expected object"}, status_code=400)

    if msg.get("id") is None and str(msg.get("method") or "").startswith("notifications/"):
        _handle(msg)
        return Response(status_code=202)

    resp = _handle(msg)
    if resp is not None:
        await queue.put(resp)
    return Response(status_code=202)


async def handle_health(_: Request) -> JSONResponse:
    return JSONResponse(
        {
            "ok": True,
            "root": str(agent_data_dir()),
            "tools": [t["name"] for t in TOOLS],
        }
    )


app = Starlette(
    routes=[
        Route("/sse", handle_sse, methods=["GET"]),
        Route("/messages", handle_messages, methods=["POST"]),
        Route("/health", handle_health, methods=["GET"]),
    ]
)


def main() -> None:
    import uvicorn

    ensure_data_layout()
    uvicorn.run(app, host="127.0.0.1", port=8876, log_level="warning")


if __name__ == "__main__":
    main()
