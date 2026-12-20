# 한투 조회 전용 원격 MCP 서버 (kis_mcp). 필요한 환경변수: KIS_APP_KEY, KIS_APP_SECRET, KIS_ENV, MCP_TOKEN
# 선택: DISCORD_WEBHOOK_URL(포럼 웹훅), DISCORD_INDEX_THREAD(종목 목록 글 id)
#       CLAUDE_SLACK_BOT_TOKEN(Claude 봇 xoxb-), CLAUDE_SLACK_ALLOWED_CHANNELS(쉼표 구분 채널 id)
FROM public.ecr.aws/docker/library/python:3.12-slim
WORKDIR /app
# 디스코드 게시용 SVG→PNG 변환(cairosvg)에 cairo와 한글 글꼴이 필요
RUN apt-get update && apt-get install -y --no-install-recommends libcairo2 fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/*
COPY kis_mcp/requirements.txt kis_mcp/requirements.txt
RUN pip install --no-cache-dir -r kis_mcp/requirements.txt
COPY kis kis
COPY kis_mcp kis_mcp
ENV PORT=8080 KIS_CACHE_DIR=/tmp/kis PYTHONUNBUFFERED=1
USER nobody
CMD ["python", "-m", "kis_mcp.server"]
