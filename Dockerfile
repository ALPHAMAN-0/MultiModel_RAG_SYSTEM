FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    EMBED_CACHE=/app/models \
    HISTORY_DB=/app/state/history.db

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

# Download the embedding models at build time, so the container starts without internet:
# bge-small for the text, jina-clip-v1 (text + image encoder, ~0.9 GB) for the figure pictures.
RUN python -c "from fastembed import TextEmbedding, ImageEmbedding; \
TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/app/models'); \
TextEmbedding('jinaai/jina-clip-v1', cache_dir='/app/models'); \
ImageEmbedding('jinaai/jina-clip-v1', cache_dir='/app/models')"

COPY app ./app
COPY scripts ./scripts
COPY static ./static
COPY data/figure_descriptions.json ./data/figure_descriptions.json

# The book is mounted at /app/data/Machine_Learning_Essentials.pdf (see docker-compose.yml).
# The index is built on first start and kept in the /app/index volume.
RUN useradd --create-home appuser \
    && mkdir -p /app/index /app/state /app/data/figures \
    && chown -R appuser /app
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
