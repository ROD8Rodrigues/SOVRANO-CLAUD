# Copyright © 2026 Christopher Chanquet — SOVRANO.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONIOENCODING=utf-8

WORKDIR /app

COPY pyproject.toml README.md LICENSE NOTICE ./
COPY src ./src
COPY prompts ./prompts
COPY config ./config

RUN pip install --no-cache-dir -e . \
    && useradd --create-home --shell /usr/sbin/nologin sovrano \
    && mkdir -p /app/var \
    && chown -R sovrano:sovrano /app

COPY --chown=sovrano:sovrano .env.example ./.env.example

USER sovrano

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).status == 200 else 1)"

CMD ["sovrano", "serve", "--host", "0.0.0.0", "--port", "8000"]
