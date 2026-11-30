# 모의 시험 서버 공용 이미지. 저장소 통합 시험 서버(tests/integration/mcp_testserver)와 같은
# 파이썬, MCP SDK 판본을 쓴다.
FROM python:3.12-slim
ARG MCP_VERSION=1.30.0
RUN pip install --no-cache-dir "mcp==${MCP_VERSION}"
COPY servers/ /srv/
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 LOG_DIR=/logs CONFIG_DIR=/config
