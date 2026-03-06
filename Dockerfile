# --- Build frontend ---
FROM node:20-alpine AS ui-build
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json* ./ 
RUN npm install
COPY frontend/ ./
RUN npm run build

# --- Backend runtime ---
FROM python:3.11-slim AS api
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# System deps (optional but helps some wheels)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
 && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./backend/

# Copy built UI into backend static directory
RUN mkdir -p backend/app/static
COPY --from=ui-build /ui/dist/ backend/app/static/

ENV PORT=8000
EXPOSE 8000

CMD ["python","-m","uvicorn","backend.app.main:app","--host","0.0.0.0","--port","8000"]
