FROM node:24-bookworm-slim AS client
ENV NEXT_TELEMETRY_DISABLED=1
WORKDIR /build
COPY web/package*.json ./
RUN npm ci --no-fund --no-audit
COPY web/ ./
RUN npm run typecheck && npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATAOFFICE_HOME=/data PORT=8000 OMP_THREAD_LIMIT=1
RUN apt-get update && apt-get install -y --no-install-recommends \
        fonts-dejavu-core tesseract-ocr tesseract-ocr-rus tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 dataoffice && useradd --system --uid 10001 --gid dataoffice dataoffice \
    && install -d -o dataoffice -g dataoffice -m 0700 /data
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt
COPY dataoffice/ dataoffice/
COPY --from=client /build/out/ web/out/
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s CMD ["python","-c","import json,urllib.request; assert json.load(urllib.request.urlopen('http://127.0.0.1:8000/health'))['ok']"]
CMD ["python","-m","uvicorn","dataoffice.api:app","--host","0.0.0.0","--port","8000","--no-access-log","--no-proxy-headers"]
