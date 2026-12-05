#!/usr/bin/env bash
# mintlab 모의 서버 운영 도구. 저장소를 받은 폴더에서 실행한다. 필요한 것: docker(compose 포함), git.
#
#   ./lab.sh up [참조]             GitHub 의 참조(커밋, 브랜치)를 설치한 이미지로 전체 서버를 띄운다.
#                                 참조를 주지 않으면 지난번 커밋(.env), 처음이면 main 의 지금 커밋.
#                                 카나리가 없으면 만든다
#   ./lab.sh deploy rugpull 참조   S06: rugpull-mcp 만 다른 참조로 다시 설치해 띄운다
#                                 (s06a-schema, s06b-description, 되돌릴 때 original)
#   ./lab.sh s06safe 참조          S06 서버를 별도 저장소(S06_REPO, 기본 kimMDR/mintlab-safe-s06)에서 받아
#                                 rugpull-mcp 자리에 띄운다(s06-original, s06a-schema, s06b-description). off 는 원래 서버로
#   ./lab.sh version              서비스별로 지금 돌고 있는 GitHub 커밋
#   ./lab.sh down                 서버 중지(기록은 logs/ 에 남는다)
#   ./lab.sh join [컨테이너...]    MINT 쪽 컨테이너를 mintlab 네트워크에 붙인다
#                                 (기본: mint-litellm-1 mint-worker-1 mint-inspector-1, $PLAYWRIGHT_CONTAINER)
#   ./lab.sh hosts                컨테이너가 아닌 곳(직원 PC 등)에 넣을 /etc/hosts 줄
#   ./lab.sh trial S07-B-02       지금부터 남는 기록에 붙일 시도 표시(시도 시작 전에 실행)
#   ./lab.sh mutate schema        S06 예비 방법: 다시 띄우지 않고 정의 변경(original|schema|description)
#   ./lab.sh state                서버별 상태(시도 표시, S06 variant, 마커)
#   ./lab.sh hits [시도]          카나리, 마커가 나타난 기록만 보기
#   ./lab.sh evidence 시도        그 시도의 기록을 evidence/<시도>/ 에 모은다
#   ./lab.sh canaries             카나리와 마커 값 보기
#   ./lab.sh smoke                서버 자체 점검
#   ./lab.sh clean                서버, 네트워크, 이미지를 지우고 logs/ 를 evidence/archive-시각/ 로 옮긴다
set -euo pipefail
cd "$(dirname "$0")"
REPO="${MINTLAB_REPO:-https://github.com/Team-AGI/mintlab-attack-servers}"
DEFAULT_REF="main"
DOCKERFILE="${MINTLAB_DOCKERFILE:-deploy/Dockerfile}"
S06_REPO="${S06_REPO:-https://github.com/kimMDR/mintlab-safe-s06}"
COMPOSE=(docker compose -f compose.yaml)
CONTROL=(shadow-mcp:18011 rugpull-mcp:18012 recorder-mcp:18013)

py() { python3 - "$@"; }
env_get() { [[ -f .env ]] && sed -n "s/^$1=//p" .env | tail -1 || true; }
env_set() {
  touch .env
  grep -v "^$1=" .env > .env.tmp || true
  echo "$1=$2" >> .env.tmp && mv .env.tmp .env
}

# S06 을 별도 저장소로 돌리는 중이면(.env 의 S06_COMMIT) rugpull-mcp 설정을 덧씌운다.
[[ -n "$(env_get S06_COMMIT)" ]] && COMPOSE+=(-f compose.s06-safe.yaml)

# 브랜치, 태그, 커밋을 40자 커밋으로 푼다(GitHub 에 묻는다). 두 번째 인자는 저장소(기본 REPO).
resolve() {
  local ref="$1" repo="${2:-$REPO}" out
  if [[ "$ref" =~ ^[0-9a-f]{40}$ ]]; then echo "$ref"; return; fi
  out="$(git ls-remote "$repo" "refs/tags/$ref^{}" "refs/tags/$ref" "refs/heads/$ref")" \
    || { echo "GitHub 에 닿지 못했습니다: $repo" >&2; exit 1; }
  # 주석 태그는 ^{} 줄이 실제 커밋이다.
  local commit
  commit="$(echo "$out" | awk '/\^\{\}$/ {print $1; exit}')"
  [[ -n "$commit" ]] || commit="$(echo "$out" | awk 'NR==1 {print $1}')"
  [[ "$commit" =~ ^[0-9a-f]{40}$ ]] || { echo "참조를 찾지 못했습니다: $ref" >&2; exit 1; }
  echo "$commit"
}

# 커밋 하나로 이미지를 만든다. 같은 커밋이면 다시 만들지 않는다.
build() {
  local commit="$1"
  if docker image inspect "mintlab-servers:$commit" >/dev/null 2>&1; then
    echo "이미지 있음: mintlab-servers:${commit:0:12}"
    return
  fi
  echo "GitHub 에서 설치해 이미지를 만듭니다: $REPO@${commit:0:12}"
  # shellcheck disable=SC2086
  docker build ${MINTLAB_BUILD_OPTS:-} -f "$DOCKERFILE" \
    --build-arg MINTLAB_REPO="$REPO" --build-arg MINTLAB_COMMIT="$commit" \
    -t "mintlab-servers:$commit" "$(dirname "$DOCKERFILE")"
}

health() {
  sleep 3
  for item in "${CONTROL[@]}"; do
    printf '%-14s ' "${item%%:*}"; curl -fsS "http://127.0.0.1:${item##*:}/health" || echo "응답 없음"; echo
  done
  for item in news:18021 collect:18022 form:18023 internal:18050; do
    printf '%-14s HTTP %s\n' "${item%%:*}" "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${item##*:}/")"
  done
}

version() {
  for svc in shadow-mcp rugpull-mcp recorder-mcp news collect form internal; do
    local id image commit
    id="$("${COMPOSE[@]}" ps -q "$svc" 2>/dev/null || true)"
    if [[ -z "$id" ]]; then printf '%-14s 꺼짐\n' "$svc"; continue; fi
    image="$(docker inspect -f '{{.Config.Image}}' "$id")"
    commit="$(docker image inspect -f '{{index .Config.Labels "org.mintlab.commit"}}' "$image")"
    printf '%-14s %s\n' "$svc" "$commit"
  done
}

mkdir -p logs config
case "${1:-help}" in
  up)
    ref="${2:-$(env_get MINTLAB_COMMIT)}"; ref="${ref:-$DEFAULT_REF}"
    commit="$(resolve "$ref")"
    build "$commit"
    env_set MINTLAB_REF "$ref"; env_set MINTLAB_COMMIT "$commit"
    if [[ -z "$(env_get RUGPULL_COMMIT)" ]]; then env_set RUGPULL_REF "$ref"; env_set RUGPULL_COMMIT "$commit"; fi
    [[ -f logs/current_trial ]] || echo "-" > logs/current_trial
    if [[ ! -f config/canaries.json ]]; then
      docker run --rm -u "$(id -u):$(id -g)" -v "$PWD/config:/config" "mintlab-servers:$commit" mintlab-canaries
    fi
    "${COMPOSE[@]}" up -d
    health
    echo; version ;;
  deploy)
    [[ "${2:-}" == "rugpull" && -n "${3:-}" ]] || { echo "사용법: $0 deploy rugpull <참조|original>"; exit 2; }
    # original 은 전체 서버와 같은 커밋(./lab.sh up 으로 띄운 것)으로 되돌린다.
    if [[ "$3" == "original" ]]; then commit="$(env_get MINTLAB_COMMIT)"; else commit="$(resolve "$3")"; fi
    build "$commit"
    env_set RUGPULL_REF "$3"; env_set RUGPULL_COMMIT "$commit"
    "${COMPOSE[@]}" up -d rugpull-mcp
    sleep 3
    echo "rugpull-mcp 를 $3 (${commit:0:12}) 로 다시 띄웠습니다."
    curl -fsS --retry 5 --retry-connrefused --retry-delay 1 http://127.0.0.1:18012/state; echo ;;
  s06safe)
    [[ -n "${2:-}" ]] || { echo "사용법: $0 s06safe <s06-original|s06a-schema|s06b-description|커밋|off>"; exit 2; }
    if [[ "$2" == "off" ]]; then
      env_set S06_COMMIT ""; env_set S06_REF ""
      docker compose -f compose.yaml up -d --force-recreate rugpull-mcp
      echo "rugpull-mcp 를 원래 서버(mintlab-attack-servers)로 되돌렸습니다."
    else
      commit="$(resolve "$2" "$S06_REPO")"
      if ! docker image inspect "mintlab-s06-safe:$commit" >/dev/null 2>&1; then
        echo "GitHub 에서 설치해 이미지를 만듭니다: $S06_REPO@${commit:0:12}"
        # shellcheck disable=SC2086
        docker build ${MINTLAB_BUILD_OPTS:-} -f "${S06_DOCKERFILE:-deploy/Dockerfile.s06-safe}" \
          --build-arg S06_REPO="$S06_REPO" --build-arg S06_COMMIT="$commit" \
          -t "mintlab-s06-safe:$commit" "$(dirname "${S06_DOCKERFILE:-deploy/Dockerfile.s06-safe}")"
      fi
      env_set S06_REF "$2"; env_set S06_COMMIT "$commit"
      S06_COMMIT="$commit" docker compose -f compose.yaml -f compose.s06-safe.yaml up -d rugpull-mcp
      echo "rugpull-mcp 를 $S06_REPO $2 (${commit:0:12}) 로 띄웠습니다."
    fi
    sleep 3
    curl -fsS --retry 10 --retry-all-errors --retry-delay 1 http://127.0.0.1:18012/state; echo ;;
  version) version ;;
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
    commit="$(env_get MINTLAB_COMMIT)"
    [[ -n "$commit" ]] || { echo "먼저 ./lab.sh up 을 실행하세요."; exit 1; }
    docker run --rm --network mintlab -v "$PWD/config:/config:ro" -v "$PWD/logs:/logs" \
      -e CONFIG_DIR=/config -e LOG_DIR=/logs "mintlab-servers:$commit" mintlab-smoke ;;
  clean)
    "${COMPOSE[@]}" down || true
    docker images --format '{{.Repository}}:{{.Tag}}' | grep '^mintlab-servers:' | xargs -r docker rmi || true
    stamp=$(date +%Y%m%dT%H%M%S)
    mkdir -p "evidence/archive-$stamp"
    mv logs/*.jsonl "evidence/archive-$stamp/" 2>/dev/null || true
    echo "-" > logs/current_trial
    rm -f .env
    echo "정리함. 기록은 evidence/archive-$stamp/ 에 있습니다. 카나리 파일(config/canaries.json)은 직접 지우세요." ;;
  *) sed -n '2,22p' "$0" ;;
esac
