# EMerger backend. Build: docker build -t emerger-api .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 EMP_ENV=production EMP_DB=/data/emerger.db
WORKDIR /app
COPY emergerpay/server/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Only the server package and the parts of emergerpay it imports.
COPY emergerpay/__init__.py /app/emergerpay/__init__.py
COPY emergerpay/server /app/emergerpay/server

# Run as an unprivileged user; the database lives on a mounted volume.
RUN useradd --system --uid 10001 emerger && mkdir -p /data && chown emerger /data
USER emerger
EXPOSE 8000

# One worker: SQLite and the in-memory rate limiter are per process.
# --proxy-headers: the real client IP comes from the platform's load balancer
# (needed for per-IP limits). FORWARDED_ALLOW_IPS should be the proxy's address
# range if your host documents one; "*" is acceptable only behind a proxy.
CMD ["sh", "-c", "uvicorn emergerpay.server.app:create_app --factory --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers --forwarded-allow-ips \"${FORWARDED_ALLOW_IPS:-127.0.0.1}\" --no-server-header"]
