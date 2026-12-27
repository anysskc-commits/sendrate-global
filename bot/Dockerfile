FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DB_PATH=/data/sendrate.db

# Unprivileged account. It owns only the data directory; the code stays read-only to it.
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Only the runtime files are copied, so .env and local databases never enter the image.
COPY bot.py db.py rates.py ratelimit.py ./

# Persist the SQLite database on a volume mounted at /data.
RUN mkdir -p /data && chown app:app /data && chmod 700 /data
VOLUME ["/data"]

USER 10001:10001
CMD ["python", "bot.py"]
