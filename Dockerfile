# Casa Sole Palermo — FAQ assistant (FastAPI + local embeddings + Claude/Mock).
# Build:  docker build -t casa-sole-palermo .
# Run:    docker compose up   (see docker-compose.yml)

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    FASTEMBED_CACHE_PATH=/app/.cache/fastembed \
    HF_HUB_DISABLE_TELEMETRY=1 \
    PORT=8000 \
    # uvicorn trusts X-Forwarded-For from the hosting proxy (real guest IP for the rate limit)
    FORWARDED_ALLOW_IPS="*"

# Non-root user. uid 1000 is also what Hugging Face Spaces uses.
RUN useradd --create-home --uid 1000 app
WORKDIR /app

# 1) Dependencies first: this layer is reused while only the code changes.
COPY pyproject.toml ./
RUN python -c "import tomllib; print('\n'.join(tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies']))" > /tmp/requirements.txt \
    && pip install -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt

# 2) Application code and data.
COPY --chown=app:app app ./app
COPY --chown=app:app knowledge_base ./knowledge_base
COPY --chown=app:app static ./static
RUN mkdir -p data .cache && chown app:app data .cache

USER app

# 3) Download the embedding model and build the RAG index at build time,
#    so the container starts in seconds and works without internet access to HF.
RUN python -m app.core.ingest

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health', timeout=4)"

# exec: uvicorn becomes PID 1 and receives the stop signal from Docker directly.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers"]
