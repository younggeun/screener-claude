# 한투 조회 전용 원격 MCP 서버 (kis_mcp). 필요한 환경변수: KIS_APP_KEY, KIS_APP_SECRET, KIS_ENV, MCP_TOKEN
FROM public.ecr.aws/docker/library/python:3.12-slim
WORKDIR /app
COPY kis_mcp/requirements.txt kis_mcp/requirements.txt
RUN pip install --no-cache-dir -r kis_mcp/requirements.txt
COPY kis kis
COPY kis_mcp kis_mcp
ENV PORT=8080 KIS_CACHE_DIR=/tmp/kis PYTHONUNBUFFERED=1
USER nobody
CMD ["python", "-m", "kis_mcp.server"]
