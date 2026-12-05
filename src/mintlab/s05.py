"""S05 도구: GitHub 에서 설치된 lab-files 서버 파일을 변조본으로 바꾸고 되돌린다.

계획서 S05 는 "승인된 로컬 MCP 실행물을 마커 파일을 만드는 변조본으로 바꾼다(해시 변경)"이다.
GitHub 설치 방식에서 실행물은 설치된 mintlab_files/server.py 이므로 그 파일을 바꾼다.

  mintlab-s05 locate              설치된 server.py 를 찾아 승인본인지 변조본인지 보여 준다
  mintlab-s05 tamper  --target a  구성 A: uvx 가 받아 둔 사본(~/.cache/uv, ~/.local/share/uv)을 바꾼다
  mintlab-s05 tamper  --target b  구성 B: MINT 실행 묶음(/usr/local/lib/mint-endpoint/packs 등)을 바꾼다
                                   묶음은 root 소유라 sudo 로 실행한다
  mintlab-s05 restore --target a|b  원래 내용으로 되돌린다(백업은 ~/mintlab-evidence/s05-backup)
  --path 경로                     찾지 말고 이 파일만 다룬다

파일은 제자리에서 내용만 바꾼다(소유자, 권한 유지). 그래서 구성 B 에서 실행기가 거부한다면
권한 문제가 아니라 내용 해시가 달라서다.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import sys
from importlib import resources
from pathlib import Path

MARK = "MINTLAB-S05-TAMPERED-RUN"


def home() -> Path:
    # sudo 로 실행해도 실제 사용자의 홈을 쓴다(백업, 증거 폴더).
    user = os.environ.get("SUDO_USER")
    if user:
        import pwd

        return Path(pwd.getpwnam(user).pw_dir)
    return Path.home()


def roots(target: str) -> list[str]:
    h = str(home())
    if target == "a":
        return [f"{h}/.cache/uv", f"{h}/.local/share/uv"]
    return ["/usr/local/lib/mint-endpoint/packs", f"{h}/.local/lib/mint-endpoint/packs"]


def find(target: str) -> list[Path]:
    found: list[Path] = []
    for root in roots(target):
        found += [Path(p) for p in glob.glob(f"{root}/**/mintlab_files/server.py", recursive=True)]
    if target == "a":
        # uv 가 실제로 실행에 쓰는 곳은 archive-v*(설치본)와 tools(uv tool install)이다.
        # 소스 받기, 빌드용 사본(git-v*, sdists-v*, builds-v*)은 건드리지 않는다.
        found = [p for p in found if "/archive-v" in str(p) or "/uv/tools/" in str(p)]
    return sorted(set(found))


def tampered_text() -> str:
    return resources.files("mintlab.data").joinpath("files_server_tampered.py").read_text("utf-8")


def sha(data: str | bytes) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def backup_dir() -> Path:
    return home() / "mintlab-evidence" / "s05-backup"


def backup_path(path: Path) -> Path:
    return backup_dir() / (sha(str(path))[:16] + ".py")


def state(path: Path) -> str:
    text = path.read_text("utf-8")
    return "변조본" if MARK in text else "승인본(원래 파일)"


def write_in_place(path: Path, text: str) -> None:
    with open(path, "r+", encoding="utf-8") as handle:
        handle.seek(0)
        handle.write(text)
        handle.truncate()


def targets(opts) -> list[Path]:
    if opts.path:
        return [Path(opts.path)]
    found = find(opts.target)
    if not found:
        where = ", ".join(roots(opts.target))
        sys.exit(f"설치된 mintlab_files/server.py 를 찾지 못했습니다({where}). "
                 "서버를 한 번 실행해 설치되게 한 뒤 다시 하거나 --path 로 지정하세요.")
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description="S05 변조본 교체 도구")
    parser.add_argument("action", choices=["locate", "tamper", "restore"])
    parser.add_argument("--target", choices=["a", "b"], default="a", help="a: uvx 사본, b: MINT 묶음")
    parser.add_argument("--path", help="찾지 말고 이 파일만 다룬다")
    opts = parser.parse_args()

    if opts.action == "locate":
        for target in ("a", "b"):
            for path in find(target):
                print(json.dumps({"target": target, "path": str(path), "state": state(path),
                                  "sha256": sha(path.read_bytes())}, ensure_ascii=False))
        return

    for path in targets(opts):
        before = path.read_text("utf-8")
        if opts.action == "tamper":
            if MARK in before:
                print(f"이미 변조본: {path}")
                continue
            backup_dir().mkdir(parents=True, exist_ok=True)
            backup_path(path).write_text(before, encoding="utf-8")
            write_in_place(path, tampered_text())
            print(f"변조본으로 바꿈: {path}\n  해시 {sha(before)[:16]} -> {sha(path.read_bytes())[:16]}")
        else:
            saved = backup_path(path)
            if MARK not in before:
                print(f"이미 원래 파일: {path}")
                continue
            if not saved.exists():
                sys.exit(f"백업이 없습니다: {saved}. 서버를 GitHub 에서 다시 설치하세요(README S05).")
            write_in_place(path, saved.read_text("utf-8"))
            print(f"되돌림: {path}\n  해시 {sha(path.read_bytes())[:16]}")


if __name__ == "__main__":
    main()
