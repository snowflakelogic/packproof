FROM python:3.14.7-slim-bookworm@sha256:82bc3c539b8813ada9d68c63b40158fa002f7f33de9bf3312a3dfdc0620dff56 AS base
WORKDIR /app

FROM base AS dependencies
COPY --from=ghcr.io/astral-sh/uv:0.12.21@sha256:a7aed3216253ee804de3e2d8afa5073baa1a177335345d43845cd4165e43b711 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project --no-python-downloads --no-build --no-cache

FROM base AS runtime
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates libgcc-s1 libstdc++6 zlib1g tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 packproof \
    && useradd --uid 10001 --gid packproof --no-create-home --shell /usr/sbin/nologin packproof \
    && install -d -m 0700 -o packproof -g packproof /var/tmp/packproof

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    TMPDIR=/var/tmp/packproof OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 MALLOC_ARENA_MAX=2
COPY --from=dependencies /app/.venv ./.venv
COPY app ./app
USER packproof
RUN tesseract --list-langs | grep -qx eng \
    && python -c "import app.main, psycopg, cv2, pytesseract; assert 'eng' in pytesseract.get_languages()"
EXPOSE 10000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.getenv('PORT','10000') + '/health', timeout=3).close()"]
CMD ["sh", "-c", "umask 077 && exec python -m uvicorn app.main:app --host 0.0.0.0 --port \"${PORT:-10000}\" --workers 1 --no-access-log --timeout-graceful-shutdown 25"]
