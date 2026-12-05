FROM node:24-bookworm-slim AS ui
WORKDIR /src
COPY frontend /src
RUN npm install && npm run build

FROM python:3.14-slim-bookworm
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend /app/backend
COPY --from=ui /src/dist /app/frontend/dist
RUN pip install --no-cache-dir \
    fastapi==0.165.1 \
    pydantic==2.14.4 \
    pydantic-settings==2.16.4 \
    numpy==2.5.5 \
    sqlalchemy==2.1.10 \
    alembic==1.20.1 \
    httpx==0.29.0 \
    uvicorn==0.55.0 \
    python-multipart==0.0.34 \
    pyyaml==6.0.4
ENV PYTHONPATH=/app/backend \
    SLEEPSCAPE_DATA_DIR=/data \
    SLEEPSCAPE_STATIC_DIR=/app/frontend/dist
VOLUME /data
EXPOSE 8098 8099
CMD ["python", "-m", "sleepscape"]
