FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PORT=8080

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# ONE worker process on purpose: debounce timers and the status scheduler are
# in-process threads. Concurrency comes from threads instead.
CMD exec gunicorn --workers 1 --threads 8 --timeout 0 --bind :$PORT "main:create_app()"
