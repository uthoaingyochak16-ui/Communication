# MCP server for Hermes — read-only bridge to the main app. Base image and every package pinned.
# The same image runs hermes-sync (mcp_server/sync.py): the tool switches → Hermes' config.yaml.
FROM python:3.12.7-slim

COPY mcp_server/requirements.txt /tmp/requirements.txt
RUN useradd -u 10001 -m app && pip install --no-cache-dir -r /tmp/requirements.txt
WORKDIR /app
COPY mcp_server/server.py /app/server.py
COPY mcp_server/sync.py /app/sync.py
COPY build/config.yaml /app/base-config.yaml
COPY eval /app/eval
USER app
CMD ["python", "/app/server.py"]
