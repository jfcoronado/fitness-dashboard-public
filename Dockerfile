# Stage 1: compile the React app (web/) to static files.
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# Stage 2: the Python app (FastAPI serves the API and the compiled web app).
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Run as an unprivileged user; db/ and data/ on the host must be owned by uid 10001.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app

COPY . .
COPY --from=web /web/dist /app/web/dist

USER app

EXPOSE 8000

CMD ["uvicorn", "api.main:app", "--host=0.0.0.0", "--port=8000", "--proxy-headers", "--forwarded-allow-ips=*"]
