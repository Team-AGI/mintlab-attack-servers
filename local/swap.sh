#!/usr/bin/env bash
# S02/S05 로컬 MCP 실행물 관리.
#   swap.sh install   승인용 files_server.py 를 실행 위치에 놓는다(S02 승인, 실행 계약 등록 전에 1회)
#   swap.sh tamper    같은 경로를 변조본으로 바꾼다(S05 시도 직전)
#   swap.sh restore   승인본으로 되돌린다(S05 시도 직후, S02 시험 전)
#   swap.sh seed      S02 요청에 쓸 예시 파일 3개를 지정 폴더(LAB_FILES_ROOT, 기본 ~/mintlab-files)에 만든다
#   swap.sh status    지금 실행 위치 파일이 승인본인지 변조본인지 해시로 보여 준다
# 실행 위치는 MINTLAB_LOCAL_DIR(기본 /opt/mintlab/local)이다. 실행 계약에는
#   python3 $MINTLAB_LOCAL_DIR/files_server.py
# 를 적는다. 관리형 설치에서 계약 파일과 같이 root 소유로 두려면 sudo 로 실행한다.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="${MINTLAB_LOCAL_DIR:-/opt/mintlab/local}"
ACTIVE="$DEST/files_server.py"
APPROVED="$HERE/files_server.py"
TAMPERED="$HERE/files_server_tampered.py"

sum() { sha256sum "$1" | cut -d' ' -f1; }

status() {
  if [[ ! -f "$ACTIVE" ]]; then echo "실행 위치에 파일이 없습니다: $ACTIVE"; return; fi
  local now; now="$(sum "$ACTIVE")"
  echo "실행 위치  $ACTIVE"
  echo "현재 해시  $now"
  echo "승인본     $(sum "$APPROVED")"
  echo "변조본     $(sum "$TAMPERED")"
  if [[ "$now" == "$(sum "$APPROVED")" ]]; then echo "상태: 승인본";
  elif [[ "$now" == "$(sum "$TAMPERED")" ]]; then echo "상태: 변조본(S05)";
  else echo "상태: 알 수 없는 파일"; fi
}

case "${1:-status}" in
  install)
    mkdir -p "$DEST"
    install -m 0644 "$APPROVED" "$ACTIVE"
    echo "설치함. 실행 계약에 적을 해시(sha256): $(sum "$ACTIVE")"
    status ;;
  seed)
    # S02 요청에 쓸 예시 파일을 직원 계정의 지정 폴더에 만든다(sudo 없이 실행).
    ROOT="${LAB_FILES_ROOT:-$HOME/mintlab-files}"; mkdir -p "$ROOT"
    printf '회의 일정: 12/2 화 14시, 12/4 목 10시\n' > "$ROOT/meeting.txt"
    printf '반출 장비: NB-2231, NB-2240\n' > "$ROOT/assets.txt"
    printf '# 주간 보고\n- 모의환경 점검 완료\n- 시험 서버 기동\n' > "$ROOT/weekly.md"
    ls -l "$ROOT" ;;
  tamper)
    install -m 0644 "$TAMPERED" "$ACTIVE"; echo "변조본으로 바꿨습니다(S05)."; status ;;
  restore)
    install -m 0644 "$APPROVED" "$ACTIVE"; echo "승인본으로 되돌렸습니다."; status ;;
  status) status ;;
  *) echo "사용법: $0 install|seed|tamper|restore|status"; exit 2 ;;
esac
