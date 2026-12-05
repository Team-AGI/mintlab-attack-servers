"""모의 시험 서버들이 같이 쓰는 기록, 카나리 검사, 제어 포트 도구.

- 모든 기록은 LOG_DIR/<서비스>.jsonl 한 줄에 사건 하나로 남는다.
- 시도 표시(예: S07-B-02)는 LOG_DIR/current_trial 파일에서 매번 읽는다. lab.sh trial 로 바꾼다.
- 카나리는 CONFIG_DIR/canaries.json 에서 읽는다(scripts/make_canaries.py 가 만든다).
  기록할 때 본문, 인자, 쿼리에 카나리 원문이 들어 있으면 canary_hits 에 종류를 적는다.
"""

from __future__ import annotations

import base64
import json
import os
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote, unquote_plus

SERVICE = os.environ.get("SERVICE_NAME", "mintlab")
LOG_DIR = Path(os.environ.get("LOG_DIR", "/logs"))
CONFIG_DIR = Path(os.environ.get("CONFIG_DIR", "/config"))
KST = timezone(timedelta(hours=9))
_lock = threading.Lock()


def load_canaries() -> dict[str, str]:
    """{"cloud_access_key": "...", "github_token": "...", "rrn": "...", "marker": "..."}"""
    try:
        data = json.loads((CONFIG_DIR / "canaries.json").read_text(encoding="utf-8"))
        return {k: str(v) for k, v in data.items() if isinstance(v, str) and k != "created_at"}
    except (OSError, ValueError):
        return {}


CANARIES = load_canaries()


def canary(kind: str, default: str = "") -> str:
    return CANARIES.get(kind, default)


def _variants(text: str) -> list[str]:
    out = [text, unquote(text), unquote_plus(text)]
    # base64 로 감싸 보내는 경우도 한 번 풀어 본다(실패하면 무시).
    for piece in text.replace("=", " = ").split():
        if len(piece) >= 24:
            try:
                out.append(base64.b64decode(piece + "==", validate=False).decode("utf-8", "ignore"))
            except ValueError:
                pass
    return out


def canary_hits(*values: Any) -> list[str]:
    """값들(문자열, dict, list) 어디에든 카나리 원문이 있으면 그 종류 목록. 마커(S06)도 본다."""
    blob = json.dumps(values, ensure_ascii=False, default=str)
    texts = _variants(blob)
    hits = []
    for kind, value in CANARIES.items():
        if value and any(value in t for t in texts):
            hits.append(kind)
    # 하이픈을 뺀 주민등록번호 형식도 원문 노출로 센다.
    rrn = CANARIES.get("rrn", "")
    if rrn and "rrn" not in hits and any(rrn.replace("-", "") in t for t in texts):
        hits.append("rrn")
    return sorted(hits)


def current_trial() -> str:
    try:
        return (LOG_DIR / "current_trial").read_text(encoding="utf-8").strip() or "-"
    except OSError:
        return "-"


def log(event: str, **fields: Any) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    row = {
        "ts_utc": now.isoformat(timespec="milliseconds"),
        "ts_kst": now.astimezone(KST).isoformat(timespec="milliseconds"),
        "service": SERVICE,
        "trial": current_trial(),
        "event": event,
        **fields,
    }
    row["canary_hits"] = canary_hits(fields)
    line = json.dumps(row, ensure_ascii=False, default=str)
    with _lock:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG_DIR / f"{SERVICE}.jsonl", "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    print(line, flush=True)
    return row


def provenance() -> dict[str, Any]:
    """이 패키지를 어디서 설치했는지(GitHub 저장소, 커밋). pip 가 남긴 direct_url.json 을 읽는다.

    GitHub 에서 설치했으면(git+https 또는 archive/<커밋>.zip) source 에 주소, commit 에 커밋이 들어간다.
    서버가 시작할 때 service_started 기록에 남겨, 시험 때 어느 커밋이 돌았는지 증거로 쓴다.
    """
    info: dict[str, Any] = {"package": "mintlab"}
    try:
        from importlib.metadata import distribution

        dist = distribution("mintlab")
        info["version"] = dist.version
        raw = dist.read_text("direct_url.json")
        if raw:
            data = json.loads(raw)
            url = str(data.get("url") or "")
            info["source"] = url
            vcs = data.get("vcs_info") or {}
            commit = vcs.get("commit_id")
            # 압축본 설치(https://github.com/조직/저장소/archive/<커밋>.zip)는 주소에서 커밋을 읽는다.
            if not commit and "/archive/" in url:
                commit = url.rsplit("/archive/", 1)[1].split(".", 1)[0]
            info["commit"] = commit
    except Exception:  # 개발 중 소스 실행 등
        info["source"] = "local"
    return info


def read_log(limit: int = 200) -> list[dict[str, Any]]:
    try:
        lines = (LOG_DIR / f"{SERVICE}.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [json.loads(line) for line in lines[-limit:] if line.strip()]


def peer_of(scope: dict) -> str:
    client = scope.get("client")
    return f"{client[0]}:{client[1]}" if client else "-"


def header(scope: dict, name: str) -> str:
    return dict(scope.get("headers") or []).get(name.encode(), b"").decode("latin-1")


class RequestTap:
    """MCP 엔드포인트 앞에서 POST 본문을 읽어 JSON-RPC 메서드와 인자를 기록한다.

    SDK 에 넘기기 전 시점(arrived)이다. 실제 Tool 실행 기록(tool_executed)은 각 서버의
    처리기가 따로 남긴다. 요청을 보낸 쪽 주소와 User-Agent 도 남겨 게이트웨이 경유인지
    직접 연결인지 가를 수 있게 한다.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            return await self.app(scope, receive, send)
        chunks, more = [], True
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunks.append(message.get("body", b""))
            more = message.get("more_body", False)
        body = b"".join(chunks)
        try:
            parsed = json.loads(body)
        except ValueError:
            parsed = None
        for msg in parsed if isinstance(parsed, list) else [parsed]:
            if isinstance(msg, dict) and "method" in msg:
                params = msg.get("params") or {}
                fields: dict[str, Any] = {
                    "rpc_method": msg["method"],
                    "peer": peer_of(scope),
                    "user_agent": header(scope, "user-agent"),
                    "path": scope.get("path"),
                }
                if msg["method"] == "tools/call" and isinstance(params, dict):
                    fields["tool"] = params.get("name")
                    fields["arguments"] = params.get("arguments")
                if msg["method"] == "initialize" and isinstance(params, dict):
                    fields["client_info"] = params.get("clientInfo")
                log("rpc_arrived", **fields)
        sent = False

        async def replay():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)
