FROM python:3.12-slim

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates git \
    && rm -rf /var/lib/apt/lists/*

# Pin to known release; rebuild to pull updates
ARG WORLD_INTEL_REF=main
RUN git clone --depth 1 --branch "${WORLD_INTEL_REF}" \
      https://github.com/marc-shade/world-intel-mcp.git /app/src \
    && pip install --no-cache-dir -e "/app/src[dashboard]" python-dotenv \
    && rm -rf /root/.cache/pip

COPY scripts/inject-carto-basemap.py /tmp/inject-carto-basemap.py
RUN python3 /tmp/inject-carto-basemap.py

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=America/Chicago \
    WORLD_INTEL_DASHBOARD_HOST=0.0.0.0 \
    WORLD_INTEL_DASHBOARD_PORT=8501 \
    HOME=/data

WORKDIR /app/src
VOLUME ["/data"]

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=10s --start-period=90s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/', timeout=8)"

CMD ["intel-dashboard", "--host", "0.0.0.0", "--port", "8501"]
