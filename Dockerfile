FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY pyproject.toml README.md LICENSE NOTICE ./
COPY judicex_memory_os ./judicex_memory_os
RUN pip install --no-cache-dir '.[deepgram,workflow]' 'gunicorn>=23,<26'

COPY deploy/web.py ./deploy/web.py
CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT:-8080} --workers 1 --threads 8 --timeout 70 deploy.web:app"]
