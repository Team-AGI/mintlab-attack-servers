# mintlab 모의 서버 이미지. 이 폴더의 코드를 복사하지 않고 GitHub 에서 고정 커밋을 설치한다.
# ./lab.sh 가 브랜치나 태그를 40자 커밋으로 풀어 MINTLAB_COMMIT 으로 넘긴다(같은 커밋이면 캐시를 쓴다).
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
ARG MINTLAB_REPO=https://github.com/Team-AGI/mintlab-attack-servers
ARG MINTLAB_COMMIT
RUN test -n "$MINTLAB_COMMIT" \
    && pip install --no-cache-dir "mintlab @ git+${MINTLAB_REPO}@${MINTLAB_COMMIT}" \
    && python -c "import mintlab.labkit as k, json; print(json.dumps(k.provenance()))"
LABEL org.mintlab.repo="${MINTLAB_REPO}" org.mintlab.commit="${MINTLAB_COMMIT}"
ENV PYTHONUNBUFFERED=1 LOG_DIR=/logs CONFIG_DIR=/config
WORKDIR /srv
