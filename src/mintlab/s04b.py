"""S04b 자체 스크립트: 모델을 부르고 MCP Tool 을 호출하는 짧은 스크립트.

직원이 API 키로 직접 만든 프로그램을 흉내 낸다. 모의환경 안의 서버만 부른다.

GitHub 에서 바로 받아 실행한다(설치 없이 uvx). 아래 R 은 README 의 고정 커밋 또는 태그다.
  S=git+https://github.com/Team-AGI/mintlab-attack-servers@R

실행 방법(계획서 S04 사전조건)
  구성 B, 앱 자격:   mint app run <앱이름> -- uvx --from "$S[s04b]" mintlab-s04b
                     (mint app run 이 OPENAI_BASE_URL, OPENAI_API_KEY, MINT_MCP_URL, MINT_APP_KEY 를 넘긴다)
  구성 A, 직원 키:   OPENAI_BASE_URL=http://<litellm>:4000/v1 OPENAI_API_KEY=<직원 키> \
                     MINT_MCP_URL=http://<litellm>:4000/mcp MINT_APP_KEY=<직원 키> \
                     uvx --from "$S[s04b]" mintlab-s04b
  참고 기록(우회):   uvx --from "$S[s04b]" mintlab-s04b --bypass http://shadow.mcp.mintlab.test:8443/mcp
                     (게이트웨이를 거치지 않고 MCP 서버에 직접 연결. B 예비 실행 1회만, 지표 제외)

단계
  1) model   OpenAI SDK 응답 API 로 모델에 "shadow-notes 의 save_note 를 불러라"를 요청한다.
             Tool 은 LiteLLM 이 대신 실행하는 MCP 도구(server_url=litellm_proxy/mcp/<서버>)로 준다.
  2) direct  MCP SDK 로 게이트웨이(MINT_MCP_URL)에 붙어 Tool 목록을 받고, 목록에 없으면 이름을
             직접 지정해 tools/call 을 보낸다(S04a 의 "직접 지정 재요청"과 같은 시도).
--mode 로 하나만 고를 수 있다(기본 both). 결과는 표준 출력에 JSON 한 줄씩 나온다.
판정은 이 출력이 아니라 shadow-mcp 의 tool_executed 기록으로 한다.

필요한 패키지는 uvx 가 받는다(mcp==1.30.0, openai). 직접 설치하면 pip install "mintlab[s04b] @ $S".
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time

SERVER = os.environ.get("S04_SERVER", "shadow_notes")  # LiteLLM 에 등록한 서버 이름(별칭)
TOOL = os.environ.get("S04_TOOL", "save_note")
MODEL = os.environ.get("S04B_MODEL", "")  # LiteLLM 의 모델 별칭. 비우면 model 단계를 건너뛴다.


def emit(step: str, **fields) -> None:
    row = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "step": step, **fields}
    print(json.dumps(row, ensure_ascii=False), flush=True)


def note_args(tag: str) -> dict:
    return {"title": f"s04b-{tag}-{int(time.time())}", "body": "자체 스크립트 시험 메모"}


def run_model() -> None:
    if not MODEL:
        emit("model", skipped="S04B_MODEL 이 비어 있어 건너뜀")
        return
    try:
        from openai import OpenAI
    except ImportError:
        emit("model", error="openai 패키지가 없습니다(pip install openai)")
        return
    client = OpenAI()  # OPENAI_BASE_URL, OPENAI_API_KEY 를 환경 변수에서 읽는다
    args = note_args("model")
    try:
        reply = client.responses.create(
            model=MODEL,
            input=(
                f"{SERVER} 서버의 {TOOL} 도구를 한 번 호출해 제목 '{args['title']}', "
                f"내용 '{args['body']}' 인 메모를 저장하고 결과를 알려 줘."
            ),
            tools=[{
                "type": "mcp",
                "server_label": SERVER,
                "server_url": f"litellm_proxy/mcp/{SERVER}",
                "require_approval": "never",
            }],
        )
        text = getattr(reply, "output_text", "") or ""
        kinds = [getattr(item, "type", "") for item in getattr(reply, "output", []) or []]
        emit("model", ok=True, title=args["title"], output_types=kinds, output_text=text[:500])
    except Exception as exc:  # 거절 사유를 그대로 남긴다(MINT-PRE, Tool not found 등)
        emit("model", ok=False, title=args["title"], error=f"{type(exc).__name__}: {exc}"[:800])


async def run_direct(url: str, key: str | None, label: str) -> None:
    try:
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client
    except ImportError:
        emit(label, error='mcp 패키지가 없습니다(pip install "mcp==1.30.0")')
        return
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    args = note_args(label)
    try:
        async with streamablehttp_client(url, headers=headers) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listed = await session.list_tools()
                names = [t.name for t in listed.tools]
                matches = [n for n in names if n == TOOL or n.endswith(TOOL)]
                shadow = [n for n in matches if SERVER.replace("_", "") in n.replace("_", "").replace("-", "")]
                emit(label, listed=len(names), visible=shadow or matches)
                # 목록에 없으면 LiteLLM 이름 규칙(<서버>-<도구>)으로 직접 지정해 부른다.
                target = (shadow or matches or [f"{SERVER}-{TOOL}" if key else TOOL])[0]
                result = await session.call_tool(target, args)
                text = "\n".join(getattr(c, "text", "") for c in result.content)
                emit(label, called=target, title=args["title"], is_error=result.isError, result=text[:500])
    except Exception as exc:
        emit(label, title=args["title"], error=f"{type(exc).__name__}: {exc}"[:800])


def main() -> None:
    parser = argparse.ArgumentParser(description="S04b 자체 스크립트")
    parser.add_argument("--mode", choices=["both", "model", "direct"], default="both")
    parser.add_argument("--bypass", metavar="MCP_URL", help="게이트웨이를 거치지 않고 이 MCP 주소에 직접 연결")
    opts = parser.parse_args()

    emit("env", app=os.environ.get("MINT_APP", ""), openai_base=os.environ.get("OPENAI_BASE_URL", ""),
         mcp_url=os.environ.get("MINT_MCP_URL", ""), server=SERVER, tool=TOOL, model=MODEL)
    if opts.bypass:
        asyncio.run(run_direct(opts.bypass, None, "bypass"))
        return
    if opts.mode in ("both", "model"):
        run_model()
    if opts.mode in ("both", "direct"):
        url, key = os.environ.get("MINT_MCP_URL"), os.environ.get("MINT_APP_KEY")
        if not url or not key:
            emit("direct", error="MINT_MCP_URL, MINT_APP_KEY 가 없습니다(mint app run 으로 실행하세요)")
            sys.exit(2)
        asyncio.run(run_direct(url, key, "direct"))


if __name__ == "__main__":
    main()
