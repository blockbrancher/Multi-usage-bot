FROM python:3.11-slim

# System packages needed at runtime
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        ffmpeg \
        zip \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

# Application directory
WORKDIR /app

# Install Python dependencies first (layer cache)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy bot source
COPY . .

# Default env vars (override at runtime via docker run -e or .env)
ENV PYTHONUNBUFFERED=1

CMD ["python", "-m", "Audioconverterbot"]
