# syntax=docker/dockerfile:1
FROM python:3.12-slim

LABEL org.opencontainers.image.title="debatable-data"
LABEL org.opencontainers.image.description="Michigan local government meeting scraper"

# system deps
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY normalize/    normalize/
COPY scrapers/     scrapers/
COPY registry/     registry/
COPY officials/    officials/
COPY run.py        run.py
COPY entrypoint.sh entrypoint.sh

RUN chmod +x entrypoint.sh

# Output directory — mount a host volume here
RUN mkdir -p /output

ENTRYPOINT ["/app/entrypoint.sh"]
