FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends stockfish \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py worker.py ./
COPY protos ./protos
COPY scripts ./scripts
COPY services ./services
COPY data ./data
COPY web ./web
RUN python scripts/gen_proto.py   # stubs always match the installed protobuf runtime

EXPOSE 10000
# default: web tier (engine in-process). Engine tier: docker run ... python worker.py
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-10000}"]
