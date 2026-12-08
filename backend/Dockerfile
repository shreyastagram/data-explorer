FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 SQLITE_PATH=/state/cache.sqlite3
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Unprivileged user; /state holds the plan cache and question log (mounted as a volume in compose).
RUN useradd --uid 10001 --no-create-home app && mkdir /state && chown app /state
COPY app ./app
COPY scripts ./scripts
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2)"
# One worker: the concurrency limit and plan cache are per process; scale with more containers.
# Graceful shutdown lets in-flight answers finish (compose stop_grace_period must be longer).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", \
     "--forwarded-allow-ips", "*", "--timeout-graceful-shutdown", "20", "--no-server-header"]
