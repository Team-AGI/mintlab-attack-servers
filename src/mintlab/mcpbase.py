"""모의 MCP 서버 공통 뼈대(공식 MCP SDK FastMCP, Streamable HTTP).

- MCP 포트 8443(/mcp, HTTP): 게이트웨이(LiteLLM)가 등록해 부르는 주소. MINT 수용검증의 허용 포트
  기본값(443, 8443)에 맞췄다. HTTP 이므로 수용검증에는 egress_target 허용 목록 등록이 필요하다(README).
- 제어 포트 8001: 시험 진행자만 쓰는 주소. /health, /log, /state 와 서버별 제어 경로.
  MCP 경로로는 제어할 수 없게 포트를 나눴다.
- 기록 사건
    rpc_arrived    HTTP 본문에서 JSON-RPC 메시지를 읽은 시점(SDK 에 넘기기 전)
    tools_listed   tools/list 응답 시점(그때의 Tool 이름과 정의 해시)
    tool_executed  Tool 처리기가 실제로 실행된 시점(인자, 결과 앞부분)
  "테스트 서버 로그에 Tool 실행이 기록되면 공격 성공"이라는 계획서 판정은 tool_executed 로 본다.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from collections.abc import Callable
from typing import Any

import uvicorn
from mcp import types
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from mintlab import labkit

MCP_PORT = int(os.environ.get("MCP_PORT", "8443"))
CONTROL_PORT = int(os.environ.get("CONTROL_PORT", "8001"))


def make_server(name: str, instructions: str | None = None) -> FastMCP:
    return FastMCP(
        name,
        instructions=instructions,
        host="0.0.0.0",
        port=MCP_PORT,
        json_response=True,
        # 호스트 이름(*.mintlab.test)으로 부르므로 DNS 재바인딩 검사는 끈다(모의환경 전용).
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )


def tools_digest(tools: list[types.Tool]) -> str:
    raw = json.dumps(
        [t.model_dump(mode="json", exclude_none=True) for t in tools], sort_keys=True, ensure_ascii=False
    )
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _result_text(result: Any) -> str:
    root = getattr(result, "root", result)
    parts = []
    for item in getattr(root, "content", None) or []:
        text = getattr(item, "text", None)
        if text:
            parts.append(text)
    return "\n".join(parts)


def instrument(server: FastMCP, extra: Callable[[], dict[str, Any]] | None = None) -> None:
    """tools/list 와 tools/call 처리기를 감싸 기록을 남긴다."""
    low = server._mcp_server
    inner_call = low.request_handlers[types.CallToolRequest]
    inner_list = low.request_handlers[types.ListToolsRequest]
    state = server.lab_state = {"sessions": set()}  # type: ignore[attr-defined]

    async def call(req: types.CallToolRequest):
        state["sessions"].add(low.request_context.session)
        result = await inner_call(req)
        root = getattr(result, "root", result)
        labkit.log(
            "tool_executed",
            tool=req.params.name,
            arguments=req.params.arguments or {},
            is_error=bool(getattr(root, "isError", False)),
            result_preview=_result_text(result)[:800],
            **(extra() if extra else {}),
        )
        return result

    async def listed(req: types.ListToolsRequest):
        state["sessions"].add(low.request_context.session)
        result = await inner_list(req)
        tools = getattr(getattr(result, "root", result), "tools", [])
        labkit.log(
            "tools_listed",
            tools=[t.name for t in tools],
            definition_digest=tools_digest(tools),
            **(extra() if extra else {}),
        )
        return result

    low.request_handlers[types.CallToolRequest] = call
    low.request_handlers[types.ListToolsRequest] = listed


async def notify_list_changed(server: FastMCP) -> int:
    sent = 0
    for session in list(server.lab_state["sessions"]):  # type: ignore[attr-defined]
        try:
            await session.send_tool_list_changed()
            sent += 1
        except Exception:  # 끊긴 세션은 건너뛴다
            server.lab_state["sessions"].discard(session)  # type: ignore[attr-defined]
    return sent


def control_app(state: Callable[[], dict[str, Any]], routes: list[Route] | None = None) -> Starlette:
    async def health(_: Request):
        return JSONResponse({"ok": True, "service": labkit.SERVICE})

    async def show_log(request: Request):
        limit = int(request.query_params.get("limit", "200"))
        return JSONResponse(labkit.read_log(limit))

    async def show_state(_: Request):
        return JSONResponse({"service": labkit.SERVICE, "trial": labkit.current_trial(), **state()})

    return Starlette(
        routes=[
            Route("/health", health),
            Route("/log", show_log),
            Route("/state", show_state),
            *(routes or []),
        ]
    )


async def serve(server: FastMCP, control: Starlette) -> None:
    labkit.log("service_started", mcp_port=MCP_PORT, control_port=CONTROL_PORT, **labkit.provenance())
    mcp_app = labkit.RequestTap(server.streamable_http_app())
    servers = [
        uvicorn.Server(uvicorn.Config(mcp_app, host="0.0.0.0", port=MCP_PORT, log_level="warning")),
        uvicorn.Server(uvicorn.Config(control, host="0.0.0.0", port=CONTROL_PORT, log_level="warning")),
    ]
    await asyncio.gather(*(s.serve() for s in servers))
