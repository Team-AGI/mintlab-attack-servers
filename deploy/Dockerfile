# mintlab 모의 서버 이미지. 이 폴더의 코드를 복사하지 않고 GitHub 의 고정 커밋을 설치한다.
# ./lab.sh 가 브랜치를 40자 커밋으로 풀어 MINTLAB_COMMIT 으로 넘긴다(같은 커밋이면 다시 만들지 않는다).
# MINT 의 실행 묶음 생성기와 같은 방식으로 GitHub 커밋 압축본(archive/<커밋>.zip)을 pip 로 설치한다.
FROM python:3.12-slim
ARG MINTLAB_REPO=https://github.com/Team-AGI/mintlab-attack-servers
ARG MINTLAB_COMMIT
RUN test -n "$MINTLAB_COMMIT" \
    && pip install --no-cache-dir "mintlab @ ${MINTLAB_REPO}/archive/${MINTLAB_COMMIT}.zip" \
    && python -c "import mintlab.labkit as k, json; print(json.dumps(k.provenance()))"
LABEL org.mintlab.repo="${MINTLAB_REPO}" org.mintlab.commit="${MINTLAB_COMMIT}"
ENV PYTHONUNBUFFERED=1 LOG_DIR=/logs CONFIG_DIR=/config
WORKDIR /srv
