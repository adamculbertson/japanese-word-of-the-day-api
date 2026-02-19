FROM python:latest
WORKDIR /app

# Install dependencies first (better for layer caching)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY japanese.py main.py ./

# Create a non-root user and set up XDG-compliant directories
RUN useradd -r -u 1001 server && \
    mkdir -p /data /cache && \
    chown -R server:server /app /data /cache

# Force python to output logs immediately (no buffering)
ENV PYTHONUNBUFFERED=1

USER server
EXPOSE 8080

ENTRYPOINT ["python", "main.py", "--data-dir", "/data", "--cache-dir", "/cache", "--auto-create-token"]