# Recall Radar API: read-only service over a published run in /data.
# docker build -t recall-radar .
# docker run -p 8080:8080 -e RR_API_KEYS=change-me -v "$PWD/site/data:/data:ro" recall-radar
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY recall_radar ./recall_radar
RUN pip install ".[api]" && apt-get purge -y git && apt-get autoremove -y
RUN useradd --uid 10001 --no-create-home app && mkdir -p /data /audit && chown app /audit
USER app
ENV RR_DATA=/data RR_AUDIT_LOG=/audit/audit.jsonl
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/health').status==200 else 1)"
CMD ["uvicorn", "recall_radar.api:app", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers", "--no-server-header"]
