FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=5000

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 5000

# Single worker with gthread keeps the in-process WebSocket hub and simulator daemon unified.
CMD ["sh", "-c", "gunicorn --worker-class gthread --workers 1 --threads 50 --timeout 0 --bind 0.0.0.0:${PORT} app:app"]
