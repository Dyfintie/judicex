FROM tailscale/tailscale:v1.104.7 AS tailscale
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY pyproject.toml README.md LICENSE NOTICE ./
COPY judicex_memory_os ./judicex_memory_os
RUN pip install --no-cache-dir '.[deepgram,workflow]' 'gunicorn>=23,<26'

COPY --from=tailscale /usr/local/bin/tailscale /usr/local/bin/tailscaled /usr/local/bin/
COPY deploy/web.py deploy/start.sh ./deploy/
CMD ["sh", "deploy/start.sh"]
