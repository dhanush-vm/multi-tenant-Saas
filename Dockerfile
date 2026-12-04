FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend ./backend
CMD ["sh", "-c", "python -m backend.db && exec uvicorn backend.main:app --host 0.0.0.0 --port 8000"]
