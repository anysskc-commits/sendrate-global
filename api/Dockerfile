# One image for the public API, the worker and the admin dashboard. Build from the repository root:
#   docker build -f api/Dockerfile -t sendrate-api .
FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SENDRATE_DB=/data/sendrate-api.db \
    SENDRATE_API_HOST=0.0.0.0

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

WORKDIR /app
COPY api ./api
COPY scripts/quote_model.py ./scripts/quote_model.py
# A starting copy of the public data. The worker downloads newer files to /data.
COPY web/data ./web/data

RUN mkdir -p /data && chown app:app /data && chmod 700 /data
VOLUME ["/data"]

USER 10001:10001
EXPOSE 8787
HEALTHCHECK --interval=60s --timeout=5s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8787/api/v1/health', timeout=4)"]
CMD ["python", "-m", "api.server"]
