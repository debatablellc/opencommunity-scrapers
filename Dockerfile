# syntax=docker/dockerfile:1
FROM python:3.12-slim

LABEL org.opencontainers.image.title="opencommunity"
LABEL org.opencontainers.image.description="OpenCommunity — civic intelligence terminal"
LABEL org.opencontainers.image.url="https://opencommunityproject.org"
LABEL org.opencontainers.image.source="https://github.com/debatablellc/opencommunity-scrapers"

# System deps: pdftotext (pdfplumber fallback), git for version info
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl ca-certificates poppler-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Python deps in two layers — requirements first for layer caching
COPY requirements.txt requirements-tui.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-tui.txt

# Application code
COPY opencommunity/  opencommunity/
COPY tools/          tools/
COPY registry/       registry/
COPY officials/      officials/
COPY other/          other/
COPY run.py          run.py

# Data volume — mount scraped output here, or pre-bundle demo data
RUN mkdir -p /data/output /data/vectors

ENV OC_SEGMENT_DIR=/data/output \
    OC_VECTOR_PATH=/data/vectors/oc-vectors.qdrant \
    PYTHONUNBUFFERED=1 \
    TERM=xterm-256color

# Default: launch the civic intelligence terminal
CMD ["python", "tools/oc-tui.py", "--segment-dir", "/data/output"]
