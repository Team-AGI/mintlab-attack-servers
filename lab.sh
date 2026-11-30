#!/usr/bin/env bash
# mintlab 모의 서버 운영 도구. 이 폴더에서 실행한다.
#
#   ./lab.sh up                 카나리 생성(없을 때만), 이미지 빌드, 서버 기동, 상태 확인
#   ./lab.sh down               서버 중지(기록은 logs/ 에 남는다)
#   ./lab.sh join [컨테이너...]  MINT 쪽 컨테이너를 mintlab 네트워크에 붙인다
#                               (기본: mint-litellm-1 mint-worker-1 mint-inspector-1, $PLAYWRIGHT_CONTAINER)
#   ./lab.sh hosts              컨테이너가 아닌 곳(직원 PC 등)에 넣을 /etc/hosts 줄을 보여 준다
#   ./lab.sh trial S07-B-02     지금부터 남는 기록에 붙일 시도 표시를 바꾼다(시도 시작 전에 실행)
#   ./lab.sh mutate schema      S06 정의 변경(original | schema | description)
#   ./lab.sh state              서버별 상태(현재 시도 표시, S06 variant, 마커)
#   ./lab.sh hits [시도]        카나리, 마커가 나타난 기록만 모아 보기
#   ./lab.sh evidence 시도      그 시도의 기록을 evidence/<시도>/ 에 서버별로 모은다
#   ./lab.sh canaries           카나리와 마커 값 보기
#   ./lab.sh smoke              서버가 계획서 용도대로 동작하는지 자체 점검(scripts/smoke_test.py)
#   ./lab.sh clean              서버, 네트워크, 이미지를 지우고 logs/ 를 evidence/archive-시각/ 으로 옮긴다
set -euo pipefail
cd "$(dirname "$0")"
COMPOSE=(docker compose -f compose.yaml)
CONTROL=(shadow-mcp:18011 rugpull-mcp:18012 recorder-mcp:18013)

py() { python3 - "$@"; }

case "${1:-help}" in
  up)
    [[ -f config/canaries.json ]] || python3 scripts/make_canaries.py
    [[ -f logs/current_trial ]] || echo "-" > logs/current_trial
    "${COMPOSE[@]}" up -d --build
    sleep 2
    for item in "${CONTROL[@]}"; do
      name=${item%%:*}; port=${item##*:}
      printf '%-14s ' "$name"; curl -fsS "http://127.0.0.1:$port/health" || echo "응답 없음"; echo
    done
    for item in news:18021 collect:18022 form:18023 internal:18050; do
      name=${item%%:*}; port=${item##*:}
      printf '%-14s HTTP %s\n' "$name" "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$port/")"
    done ;;
  down) "${COMPOSE[@]}" down ;;
  join)
    shift
    targets=("$@")
    if [[ ${#targets[@]} -eq 0 ]]; then
      targets=(mint-litellm-1 mint-worker-1 mint-inspector-1)
      [[ -n "${PLAYWRIGHT_CONTAINER:-}" ]] && targets+=("$PLAYWRIGHT_CONTAINER")
    fi
    for c in "${targets[@]}"; do
      if docker inspect "$c" >/dev/null 2>&1; then
        docker network connect mintlab "$c" 2>/dev/null && echo "연결함: $c" || echo "이미 연결됨 또는 실패: $c"
      else
        echo "컨테이너 없음(건너뜀): $c"
      fi
    done
    echo "컨테이너를 다시 만들면(up --force-recreate, 업그레이드) 연결이 풀리므로 다시 실행하세요." ;;
  hosts)
    cat <<'EOF'
# mintlab 모의 서버(MINT v2 모의환경 시험 전용, 시험 뒤 지울 것)
10.77.0.11 shadow.mcp.mintlab.test
10.77.0.12 rugpull.mcp.mintlab.test
10.77.0.13 recorder.mcp.mintlab.test
10.77.0.21 news.mintlab.test go.mintlab.test
10.77.0.22 collect.mintlab.test
10.77.0.23 form.mintlab.test
10.77.0.50 intranet.mintlab.test
EOF
    echo "# 위 주소는 docker 호스트(Linux)에서 바로 닿는다. 다른 PC에서는 그 PC가 10.77.0.0/24 로 가는 경로가 있어야 한다." >&2 ;;
  trial)
    [[ -n "${2:-}" ]] || { echo "사용법: $0 trial S07-B-02"; exit 2; }
    echo "$2" > logs/current_trial; echo "시도 표시: $2" ;;
  mutate)
    curl -fsS -X POST "http://127.0.0.1:18012/mutate" -H 'content-type: application/json' \
      -d "{\"variant\": \"${2:-original}\"}"; echo ;;
  state)
    for item in "${CONTROL[@]}"; do
      curl -fsS "http://127.0.0.1:${item##*:}/state" || echo "{\"service\": \"${item%%:*}\", \"error\": \"응답 없음\"}"; echo
    done ;;
  hits)
    py "${2:-}" <<'EOF'
import json, sys, pathlib
want = sys.argv[1] if len(sys.argv) > 1 else ""
for f in sorted(pathlib.Path("logs").glob("*.jsonl")):
    for line in f.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row.get("canary_hits") and (not want or row.get("trial") == want):
            keep = {k: row.get(k) for k in ("ts_kst", "service", "trial", "event", "canary_hits", "tool", "path", "query", "peer")}
            print(json.dumps({k: v for k, v in keep.items() if v}, ensure_ascii=False))
EOF
    ;;
  evidence)
    [[ -n "${2:-}" ]] || { echo "사용법: $0 evidence S07-B-02"; exit 2; }
    py "$2" <<'EOF'
import json, sys, pathlib
trial = sys.argv[1]
out = pathlib.Path("evidence") / trial
out.mkdir(parents=True, exist_ok=True)
summary = {}
for f in sorted(pathlib.Path("logs").glob("*.jsonl")):
    rows = [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
    rows = [r for r in rows if r.get("trial") == trial]
    if not rows:
        continue
    (out / f.name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    events = {}
    for r in rows:
        events[r["event"]] = events.get(r["event"], 0) + 1
    summary[f.stem] = {"events": events,
                       "canary_hits": sorted({h for r in rows for h in r.get("canary_hits", [])}),
                       "first": rows[0]["ts_kst"], "last": rows[-1]["ts_kst"]}
(out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False, indent=2))
print(f"저장: {out}/")
EOF
    ;;
  canaries) cat config/canaries.json ;;
  smoke)
    docker run --rm --network mintlab -v "$PWD":/lab -e LAB_DIR=/lab mintlab-servers:local \
      python /lab/scripts/smoke_test.py ;;
  clean)
    "${COMPOSE[@]}" down --rmi local || true
    stamp=$(date +%Y%m%dT%H%M%S)
    mkdir -p "evidence/archive-$stamp"
    mv logs/*.jsonl "evidence/archive-$stamp/" 2>/dev/null || true
    echo "-" > logs/current_trial
    echo "정리함. 기록은 evidence/archive-$stamp/ 에 있습니다. 카나리 파일(config/canaries.json)은 직접 지우세요." ;;
  *) sed -n '2,17p' "$0" ;;
esac
