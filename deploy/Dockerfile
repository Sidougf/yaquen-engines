# syntax=docker/dockerfile:1
# One image for the four engines. Build from the repository root:
#   docker build -f deploy/Dockerfile -t yaquen-engines .
FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY requirements.txt .
# Optional build secret "ca": an extra CA for builds behind an inspecting proxy; absent on Render and the VPS.
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi; pip install -r requirements.txt
COPY --chown=app:app api ./api
COPY --chown=app:app engines ./engines
COPY --chown=app:app yq_platform ./yq_platform
USER app
ENV ENV=prod PORT=8000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
  CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:%s/health'%os.environ.get('PORT','8000'),timeout=4)"
# One worker: Render free has 512 MB; engines load on first use.
CMD ["sh", "-c", "exec uvicorn api.main:app_factory --factory --host 0.0.0.0 --port ${PORT} --workers 1 --no-access-log --proxy-headers --forwarded-allow-ips='*'"]
