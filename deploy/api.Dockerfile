# API and worker image (same image, different command). Build context: repository root.
# Holds two Python environments: the root project, and PaddleOCR's own (tools/ocr_engines/paddle),
# which needs numpy < 2.4 (see DECISIONS.md). OCR model weights are baked in at build time, so the
# running containers never download anything.
FROM python:3.12-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /uvx /usr/local/bin/
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgomp1 libgl1 libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 1000 app \
 && mkdir /data && chown app:app /data  # a new named volume inherits this owner

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_NO_CACHE=1 \
    PYTHONUNBUFFERED=1 PATH=/app/.venv/bin:$PATH \
    PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True
WORKDIR /app
RUN chown app:app /app
USER app

# PaddleOCR environment first: large and rarely changes.
COPY --chown=app:app tools/ocr_engines/paddle/pyproject.toml tools/ocr_engines/paddle/uv.lock tools/ocr_engines/paddle/
RUN cd tools/ocr_engines/paddle && uv sync --frozen
COPY --chown=app:app tools/ocr_engines/paddle/run.py tools/ocr_engines/paddle/worker.py tools/ocr_engines/paddle/
RUN cd tools/ocr_engines/paddle \
 && uv run --frozen python -c "from run import OCR_SETTINGS, PaddleOCR; PaddleOCR(**OCR_SETTINGS)"

COPY --chown=app:app pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY --chown=app:app . .
RUN uv sync --frozen --no-dev

ENV DOC2SHEET_DATA_DIR=/data OMP_NUM_THREADS=6
EXPOSE 8000
CMD ["uvicorn", "--factory", "doc2sheet_api.app:create_app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
