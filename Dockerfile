FROM python:3.14.7-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home planner
USER planner

FROM base AS backend
COPY backend/ backend/
CMD ["sh", "-c", "python -m backend.init_db && exec python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000"]

FROM base AS frontend
COPY .streamlit/config.toml .streamlit/config.toml
COPY frontend/ frontend/
CMD ["python", "-m", "streamlit", "run", "frontend/app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
