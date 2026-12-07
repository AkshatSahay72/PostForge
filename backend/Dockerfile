FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# System dependencies for Pillow + libraqm (Devanagari/Gurmukhi shaping) and psycopg
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    pkg-config \
    libpq-dev \
    libraqm0 \
    libraqm-dev \
    libfribidi0 \
    libfribidi-dev \
    libharfbuzz0b \
    libharfbuzz-dev \
    libfreetype6-dev \
    libjpeg62-turbo-dev \
    zlib1g-dev \
    libwebp-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

# Verify Pillow has libraqm enabled for Devanagari and Gurmukhi shaping
RUN python -c "from PIL import features; assert features.check('raqm'), 'Pillow libraqm support is required'"

COPY . .

EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
