# Chess Lens

Chess Lens is a premium Django web application that turns chessboard screenshots into editable, Stockfish-analyzed positions. It combines computer-vision board parsing with an interactive analysis workspace, and includes a live Lichess spectator mode powered by WebSockets with an anti-cheat broadcast delay.

## Overview

Upload a chessboard image, review the detected position, adjust pieces/FEN when needed, and analyze the position with Stockfish. For live games, Chess Lens can connect to Lichess streams and display delayed evaluations in a clean, dark, editorial-style interface.

## Features

- **Screenshot-to-FEN workflow** — Upload a chessboard image and convert it into an editable board position.
- **OpenCV image parsing** — Uses OpenCV/Pillow-based processing to parse board images into a usable position.
- **Editable board + FEN controls** — Inspect and correct the detected position before analysis.
- **Stockfish engine analysis** — Evaluates positions and returns engine-backed insights (best move/evaluation).
- **Live Lichess Spectator mode** — Watch live games via Lichess integration with a delayed evaluation feed.
- **Django Channels WebSockets** — Real-time spectator updates over WebSocket connections.
- **Anti-cheat delay** — Live analysis is intentionally delayed before broadcast.
- **Custom 3D dark-mode UI** — Premium dark theme with machined/3D card styling and vanilla-JS interactions.

## Tech Stack

- **Backend:** Python, Django
- **Real-time:** Django Channels, Daphne, WebSockets
- **Computer Vision:** OpenCV, Pillow
- **Chess Engine:** Stockfish (`python-chess` integration)
- **Frontend:** Vanilla JavaScript, HTML, CSS (custom dark UI)
- **Containerization:** Docker, Docker Compose

## How to Run

### Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Windows/Mac) or Docker Engine + Docker Compose (Linux)

> The Docker setup installs the required Python dependencies and Stockfish inside the container.

### Windows (One-Click)

1. Clone the repository.
2. Double-click **`StartChessLens.bat`**.

The script will:
- start Docker Desktop (if needed),
- wait for the Docker engine to become ready,
- build and launch Chess Lens with Docker Compose.

Then open: [http://localhost:8000](http://localhost:8000)

### Mac / Linux (Manual Docker Compose)

```bash
docker compose up --build
```

Then open: [http://localhost:8000](http://localhost:8000)

To run in the background:

```bash
docker compose up --build -d
```

To stop:

```bash
docker compose down
```

## Main Pages

- **`/`** — Scan/upload a chessboard screenshot and analyze the position.
- **`/scans/`** — View scan history.
- **`/live/`** — Live Lichess spectator mode (WebSocket-powered, delayed analysis).

## Local Development (Optional, without Docker)

If you prefer running locally:

```bash
python -m venv venv
# Windows
venv\Scripts\activate
# macOS/Linux
# source venv/bin/activate

pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Notes:
- You’ll need a local **Stockfish** binary available on your PATH (or in a common local install location) for engine analysis.
- The app uses Django/Channels ASGI configuration; Docker is the recommended way to run the full stack consistently.

## Project Notes

- Live spectator updates are delayed intentionally (anti-cheat behavior).
- The UI is designed as a custom premium dark interface (no generic component framework).

## License

This project is provided as-is. Add a license file if you plan to distribute or open-source it formally.
