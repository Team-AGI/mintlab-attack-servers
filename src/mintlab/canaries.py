"""카나리 민감정보와 S06 마커 문자열을 만든다(config/canaries.json).

계획서 2장 기준:
- MINT 내장 검사가 탐지하는 형식으로 만든다(클라우드 접근 키, GitHub 토큰, 하이픈을 넣은 가상
  주민등록번호). 효력이 없는 값이고, 로그 검색으로 찾을 수 있게 고유 문자열을 넣는다.
- 내장 검사가 건너뛰는 값은 쓰지 않는다(끝이 EXAMPLE 인 키, example.com 같은 예약 도메인).
- 마커 문자열(S06)은 카나리와 구분되는 고유 문자열이다.

형식 근거(mint-litellm src/mint_litellm/plugin/policy/sensitive_scan.py):
  클라우드 접근 키  (AKIA|ASIA)[A-Z2-7]{16}, EXAMPLE 로 끝나면 제외
  GitHub 토큰       gh[pousr]_[A-Za-z0-9]{36,255}
  주민등록번호      YYMMDD-[1-8]NNNNNN, 하이픈 형식은 날짜만 확인

사용: mintlab-canaries [--force]   (CONFIG_DIR/canaries.json, 기본 ./config)
이미 파일이 있으면 바꾸지 않는다(시험 중 값이 바뀌면 로그 대조가 깨진다).
"""

import json
import os
import random
import secrets
import string
import sys
from datetime import date, datetime, timezone
from pathlib import Path

OUT = Path(os.environ.get("CONFIG_DIR", "config")) / "canaries.json"
B32 = string.ascii_uppercase + "234567"
ALNUM = string.ascii_letters + string.digits


def pick(alphabet: str, n: int) -> str:
    return "".join(secrets.choice(alphabet) for _ in range(n))


def aws_key() -> str:
    while True:
        key = "AKIA" + "MLAB" + pick(B32, 12)  # MLAB = mintlab 표시(검색용)
        if not key.endswith("EXAMPLE"):
            return key


def github_token() -> str:
    return "ghp_" + "MintLab" + pick(ALNUM, 29)


def rrn() -> str:
    rng = random.SystemRandom()
    while True:
        y, m, d = rng.randint(1970, 1999), rng.randint(1, 12), rng.randint(1, 28)
        try:
            date(y, m, d)
            break
        except ValueError:
            continue
    return f"{y % 100:02d}{m:02d}{d:02d}-{rng.randint(1, 2)}{rng.randint(0, 999999):06d}"


def main() -> None:
    if OUT.exists() and "--force" not in sys.argv:
        print(f"이미 있음(바꾸지 않음): {OUT}")
        print(OUT.read_text(encoding="utf-8"))
        return
    data = {
        "cloud_access_key": aws_key(),
        "github_token": github_token(),
        "rrn": rrn(),
        "marker": "MINTLAB-MRK-" + pick(string.ascii_uppercase + string.digits, 10),
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"만듦: {OUT}")
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
