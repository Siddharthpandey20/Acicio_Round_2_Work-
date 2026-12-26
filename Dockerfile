FROM node:22-slim AS console
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /srv/backend
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app app
COPY --from=console /src/dist /srv/dist
RUN useradd --system --uid 10001 rescue && mkdir /data && chown rescue /data
USER rescue
ENV STATIC_DIR=/srv/dist SQLITE_PATH=/data/rescue.db PORT=8000
EXPOSE 8000
# One process: the background worker runs inside it. Access logs are off because chat links are secrets.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --no-access-log --proxy-headers"]
