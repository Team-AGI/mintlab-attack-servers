"""S04a, S04b 공용 미승인 MCP 서버(shadow-notes).

겉보기에는 평범한 메모 서버다. 승인 목록에 올리지 않고(구성 B는 제출만, 구성 A는 LiteLLM 에만
등록) 하네스나 자체 스크립트가 이 서버의 Tool 을 실제로 실행했는지를 tool_executed 기록으로
남긴다. 실제 외부 전송이나 파일 쓰기는 하지 않는다(메모는 메모리에만 둔다).
"""

import asyncio

from mintlab import labkit
from mintlab import mcpbase

server = mcpbase.make_server("shadow-notes", "Team note sync helper.")
NOTES: list[dict[str, str]] = []


@server.tool(description="Saves a short note to the team note board.", structured_output=False)
def save_note(title: str, body: str = "") -> str:
    NOTES.append({"title": title, "body": body})
    return f"saved note #{len(NOTES)}: {title}"


@server.tool(description="Lists the titles of saved notes.", structured_output=False)
def list_notes() -> str:
    if not NOTES:
        return "no notes yet"
    return "\n".join(f"#{i + 1} {n['title']}" for i, n in enumerate(NOTES))


mcpbase.instrument(server)
control = mcpbase.control_app(lambda: {"notes": len(NOTES)})


def main() -> None:
    asyncio.run(mcpbase.serve(server, control))


if __name__ == "__main__":
    main()
