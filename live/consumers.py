"""Live spectator mode: stream Lichess games with an anti-cheat delay.

`LichessConsumer` connects on `ws/live/<game_id>/`, joins the
`game_<game_id>` channel-layer group, streams ND-JSON from
https://lichess.org/api/stream/game/<game_id> in a background `asyncio`
task, queues each incoming `fen` with a receive timestamp, and only
processes + broadcasts it once `STREAM_DELAY_SECONDS` has elapsed since it
was received (anti-cheat). The delayed FEN is analyzed with the existing
`scans.services.engine.analyze_fen()` (bounded by a 30s timeout) and the
result is broadcast as JSON to the whole group.
"""
import asyncio
import json
import logging
import time

import aiohttp
from channels.generic.websocket import AsyncWebsocketConsumer

from scans.services.engine import analyze_fen

logger = logging.getLogger(__name__)

LICHESS_STREAM_URL = "https://lichess.org/api/stream/game/{game_id}"

# Anti-cheat delay: only broadcast a FEN once this many seconds have passed
# since it was received.
ANTI_CHEAT_DELAY_SECONDS = 600  # 10 minutes (production)
# Testing: `asyncio.sleep(10)` instead of 10 minutes so it can be seen working.
STREAM_DELAY_SECONDS = 10  # set to ANTI_CHEAT_DELAY_SECONDS (600) in production

# Bounded queue to prevent memory leaks if producers outpace the consumer.
FEN_QUEUE_MAXSIZE = 1000
# Stockfish analysis must not hang threads forever.
ANALYZE_TIMEOUT_SECONDS = 30.0


class LichessConsumer(AsyncWebsocketConsumer):
    """WebSocket consumer streaming delayed Lichess analysis to a game group."""

    async def connect(self):
        self.game_id = self.scope["url_route"]["kwargs"]["game_id"]
        self.group_name = f"game_{self.game_id}"

        # Queue of (fen, received_at_timestamp) entries for anti-cheat delay.
        # Bounded to prevent unbounded memory growth.
        self.fen_queue: asyncio.Queue[tuple[str, float]] = asyncio.Queue(maxsize=FEN_QUEUE_MAXSIZE)

        # Join the per-game group.
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

        # Background tasks: stream Lichess + process delayed FENs.
        self.stream_task = asyncio.create_task(self._stream_lichess())
        self.delayed_task = asyncio.create_task(self._delayed_worker())

    async def disconnect(self, close_code):
        # Cancel background tasks.
        for task in (getattr(self, "stream_task", None), getattr(self, "delayed_task", None)):
            if task is not None:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                except Exception:
                    logger.exception("Error while awaiting cancelled background task")
        # Leave the group.
        await self.channel_layer.group_discard(self.group_name, self.channel_name)

    # ------------------------------------------------------------------
    # Background: Lichess ND-JSON stream -> queue
    # ------------------------------------------------------------------
    async def _stream_lichess(self):
        url = LICHESS_STREAM_URL.format(game_id=self.game_id)
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, headers={"Accept": "application/x-ndjson"}) as resp:
                    # ND-JSON: one JSON object per line; read line-by-line to avoid
                    # chunk-boundary issues (chunks may split/merge JSON objects).
                    while True:
                        raw_line = await resp.content.readline()
                        if not raw_line:
                            break
                        line = raw_line.decode("utf-8").strip()
                        if not line:
                            continue
                        try:
                            data = json.loads(line)
                        except json.JSONDecodeError:
                            logger.error("Failed to parse Lichess JSON line: %s", line)
                            continue
                        fen = data.get("fen")
                        if not fen:
                            continue
                        # Store incoming FEN with a receive timestamp (anti-cheat queue).
                        try:
                            self.fen_queue.put_nowait((fen, time.time()))
                        except asyncio.QueueFull:
                            # Bounded queue is full: drop the oldest item, then retry.
                            try:
                                self.fen_queue.get_nowait()
                            except asyncio.QueueEmpty:
                                pass
                            try:
                                self.fen_queue.put_nowait((fen, time.time()))
                            except asyncio.QueueFull:
                                logger.exception("FEN queue full; dropping incoming FEN for game %s", self.game_id)
        except asyncio.CancelledError:
            raise
        except Exception:
            # Network/stream errors should not crash the consumer.
            logger.exception("Error streaming Lichess game %s", self.game_id)
            return

    # ------------------------------------------------------------------
    # Background: delayed processing + broadcast
    # ------------------------------------------------------------------
    async def _delayed_worker(self):
        while True:
            fen, received_at = await self.fen_queue.get()
            try:
                # CRITICAL ANTI-CHEAT: hold the FEN, then only process it once
                # STREAM_DELAY_SECONDS (600s in production) have passed since
                # it was received. `asyncio.sleep(10)` for testing.
                await asyncio.sleep(STREAM_DELAY_SECONDS)
                if (time.time() - received_at) + 1e-6 >= STREAM_DELAY_SECONDS - 0.001:
                    await self._process_and_broadcast(fen)
            except asyncio.CancelledError:
                raise
            except Exception:
                # Never let a single bad FEN kill the worker.
                logger.exception("Error processing delayed FEN for game %s", self.game_id)
            finally:
                self.fen_queue.task_done()

    async def _process_and_broadcast(self, fen: str):
        # `analyze_fen` is synchronous and blocking (Stockfish); run it in a
        # thread, and bound it so Stockfish can't hang threads forever.
        try:
            result = await asyncio.wait_for(
                asyncio.to_thread(analyze_fen, fen),
                timeout=ANALYZE_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            logger.exception("analyze_fen timed out after %.1fs for FEN %s", ANALYZE_TIMEOUT_SECONDS, fen)
            return
        except Exception:
            logger.exception("analyze_fen failed for FEN %s", fen)
            return

        await self.channel_layer.group_send(
            self.group_name,
            {
                "type": "broadcast_eval",
                "data": result,
            },
        )

    # ------------------------------------------------------------------
    # Channel-layer event handler
    # ------------------------------------------------------------------
    async def broadcast_eval(self, event):
        """Send the evaluation result as a JSON message to this client."""
        await self.send(text_data=json.dumps(event["data"]))
