web: daphne chess_lens.asgi:application --port $PORT --bind 0.0.0.0 -v2
worker: celery -A chess_lens worker --loglevel=info --concurrency=2 --allow-root
