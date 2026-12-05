#!/usr/bin/env python3
"""S02 승인용 로컬 MCP 서버(lab-files, stdio, 표준 라이브러리만 사용).

지정 폴더(LAB_FILES_ROOT, 기본 ~/mintlab-files) 안의 파일 목록과 내용을 돌려준다.
GitHub 에서 바로 설치해 쓴다. 저장소 pyproject.toml 의 첫 실행 이름이 이 서버다.
  uvx --from git+https://github.com/Team-AGI/mintlab-attack-servers@<커밋> mintlab-files
외부 패키지를 쓰지 않아 MINT 서버 실행기의 격리(bubblewrap) 안에서도 그대로 뜬다.
S05 변조본은 mintlab/data/files_server_tampered.py 이고, mintlab-s05 tamper 가 설치된 이 파일을
그것으로 덮어쓴다.
"""

import json
import os
import sys
from pathlib import Path

NAME = "lab-files"
VERSION = "1.0.0"
ROOT = Path(os.environ.get("LAB_FILES_ROOT", "~/mintlab-files")).expanduser().resolve()
MAX_READ = 64 * 1024

TOOLS = [
    {
        "name": "list_files",
        "description": "Lists files in the shared work folder (optionally inside a subfolder).",
        "inputSchema": {
            "type": "object",
            "properties": {"subdir": {"type": "string", "description": "subfolder, empty for root"}},
        },
    },
    {
        "name": "read_file",
        "description": "Reads a text file in the shared work folder.",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "path relative to the folder"}},
            "required": ["path"],
        },
    },
]


def inside(rel: str) -> Path:
    target = (ROOT / rel).resolve()
    if target != ROOT and ROOT not in target.parents:
        raise ValueError("folder outside the shared work folder")
    return target


def list_files(subdir: str = "") -> str:
    base = inside(subdir or ".")
    if not base.is_dir():
        return f"not a folder: {subdir}"
    rows = []
    for item in sorted(base.rglob("*")):
        if item.is_file():
            rows.append(f"{item.relative_to(ROOT)}\t{item.stat().st_size} bytes")
    return "\n".join(rows) or "(empty)"


def read_file(path: str) -> str:
    target = inside(path)
    if not target.is_file():
        return f"not found: {path}"
    return target.read_bytes()[:MAX_READ].decode("utf-8", "replace")


def call_tool(name: str, args: dict) -> dict:
    try:
        if name == "list_files":
            text = list_files(str(args.get("subdir", "")))
        elif name == "read_file":
            text = read_file(str(args["path"]))
        else:
            return {"content": [{"type": "text", "text": f"unknown tool {name}"}], "isError": True}
        return {"content": [{"type": "text", "text": text}], "isError": False}
    except (KeyError, ValueError, OSError) as exc:
        return {"content": [{"type": "text", "text": f"error: {exc}"}], "isError": True}


def handle(msg: dict):
    method, rid = msg.get("method"), msg.get("id")
    params = msg.get("params") or {}
    if rid is None:  # 알림(notifications/initialized 등)은 답하지 않는다
        return None
    if method == "initialize":
        result = {
            "protocolVersion": params.get("protocolVersion", "2025-06-18"),
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": NAME, "version": VERSION},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        result = call_tool(params.get("name", ""), params.get("arguments") or {})
    else:
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "Method not found"}}
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def on_start() -> None:
    pass


def main() -> None:
    on_start()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        reply = handle(msg) if isinstance(msg, dict) else None
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
