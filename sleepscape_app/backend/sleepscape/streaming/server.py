"""HTTP listener that serves only the opaque stream URL.

Cast's media receiver stays in buffering when a live MP3 arrives as HTTP/1.1
chunked transfer. The response is HTTP/1.0 with a raw body, which is the form
that receiver will actually play.
"""

import asyncio
import threading

from sleepscape.streaming.ring import FrameRing


class StreamRegistry:
    def __init__(self) -> None:
        self._tokens: dict[str, FrameRing] = {}
        self.clients = 0

    def publish(self, token: str, ring: FrameRing) -> None:
        self._tokens[token] = ring

    def revoke(self, token: str) -> None:
        self._tokens.pop(token, None)

    def ring_for(self, token: str) -> FrameRing | None:
        return self._tokens.get(token)


class RawStreamServer:
    """One listening socket for GET /stream/{token}/audio.mp3."""

    def __init__(self, registry: StreamRegistry, host: str, port: int) -> None:
        self.registry = registry
        self.host = host
        self.port = port
        self.started = False
        self.should_exit = False
        self._server: asyncio.Server | None = None

    def run(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(self._start())
        while not self.should_exit:
            loop.run_until_complete(asyncio.sleep(0.1))
        if self._server is not None:
            self._server.close()
            loop.run_until_complete(self._server.wait_closed())
        loop.close()

    async def _start(self) -> None:
        self._server = await asyncio.start_server(self._handle, self.host, self.port)
        self.started = True

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            header = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5)
        except (TimeoutError, asyncio.IncompleteReadError, ConnectionError):
            writer.close()
            return
        line = header.split(b"\r\n", 1)[0].decode("latin1", errors="replace")
        parts = line.split(" ")
        token = _token_from_path(parts[1]) if len(parts) >= 2 and parts[0] == "GET" else ""
        ring = self.registry.ring_for(token) if token else None
        if ring is None:
            body = b'{"detail":"unknown stream"}'
            writer.write(
                b"HTTP/1.0 404 Not Found\r\nContent-Type: application/json\r\nContent-Length: "
                + str(len(body)).encode()
                + b"\r\nConnection: close\r\n\r\n"
                + body
            )
            await writer.drain()
            writer.close()
            return
        writer.write(
            b"HTTP/1.0 200 OK\r\n"
            b"Content-Type: audio/mpeg\r\n"
            b"Cache-Control: no-store\r\n"
            b"Connection: close\r\n"
            b"icy-name: SleepScape\r\n"
            b"\r\n"
        )
        await writer.drain()
        self.registry.clients += 1
        ring.listeners += 1
        sequence = ring.latest_sequence()
        try:
            while not self.should_exit:
                frame = await asyncio.to_thread(ring.wait_next, sequence, 1.0)
                if frame is None:
                    if self.registry.ring_for(token) is None:
                        break
                    continue
                sequence = frame.sequence
                writer.write(frame.payload)
                await writer.drain()
        except (ConnectionError, RuntimeError):
            return
        finally:
            self.registry.clients = max(0, self.registry.clients - 1)
            ring.listeners = max(0, ring.listeners - 1)
            writer.close()


def _token_from_path(path: str) -> str:
    prefix = "/stream/"
    suffix = "/audio.mp3"
    path = path.split("?", 1)[0]
    if not path.startswith(prefix) or not path.endswith(suffix):
        return ""
    return path[len(prefix) : -len(suffix)]


def serve_in_thread(registry: StreamRegistry, host: str, port: int) -> tuple[RawStreamServer, threading.Thread]:
    server = RawStreamServer(registry, host, port)
    thread = threading.Thread(target=server.run, name="sleepscape-stream", daemon=True)
    thread.start()
    return server, thread
