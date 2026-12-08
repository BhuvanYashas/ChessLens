# ChessLens Django backend
FROM python:3.12-slim

# Python runtime hygiene
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install system dependencies + the Stockfish engine binary.
# Debian installs stockfish to /usr/games; symlink it onto PATH so
# scans/services/engine.py finds it via shutil.which("stockfish").
RUN apt-get update \
    && apt-get install -y \
       stockfish \
       libgl1 \
       libglib2.0-0 \
       libgomp1 \
    && ln -sf /usr/games/stockfish /usr/local/bin/stockfish \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the project
COPY . .

RUN python manage.py collectstatic --noinput
RUN python manage.py migrate

EXPOSE 8000

CMD ["sh", "-c", "daphne chess_lens.asgi:application --port ${PORT:-8000} --bind 0.0.0.0"]
