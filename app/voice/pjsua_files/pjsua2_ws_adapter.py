"""
PJSUA2FakeWebSocket

FastAPIWebsocketTransport was written to talk to a real fastapi.WebSocket.
It only ever calls a small number of methods on it though - so instead of
writing a whole new pipecat Transport subclass from scratch, we write an
object that answers to the same calls, backed by PJSUA2 audio instead of
a real WebSocket connection. This is the same trick as a Twilio Media
Stream WebSocket, just swapping what's on the other end of the "wire".

Confirmed against the real pipecat 1.6.0 source
(pipecat/transports/websocket/fastapi.py) - this implements exactly the
methods FastAPIWebsocketClient / FastAPIWebsocketInputTransport /
FastAPIWebsocketOutputTransport actually call:
  - .client_state / .application_state   (compared against WebSocketState)
  - .receive()                            (async, ASGI-message-shaped dict)
  - .send_bytes() / .send_text()          (async)
  - .close()                              (async)
  - .headers.get(...)                     (only if allowed_origins is set)
"""

import asyncio
from typing import Callable, Optional

from starlette.websockets import WebSocketState


class PJSUA2FakeWebSocket:
    def __init__(self):
        self.client_state = WebSocketState.CONNECTED
        self.application_state = WebSocketState.CONNECTED
        self.headers: dict = {}  # empty dict .get() works fine if ever checked

        self._inbound_queue: asyncio.Queue = asyncio.Queue()

        # CallSession sets this to a plain-Python callback (e.g. deque.append)
        # so outbound TTS bytes reach the PJSUA2 audio bridge.
        self.outbound_callback: Optional[Callable[[bytes], None]] = None

    # --- fed from CallSession.push_inbound_pcm (asyncio-loop side) ---
    def feed_inbound(self, pcm_bytes: bytes):
        self._inbound_queue.put_nowait(pcm_bytes)

    # --- interface FastAPIWebsocketTransport actually calls ---
    async def receive(self):
        if self.application_state == WebSocketState.DISCONNECTED:
            return {"type": "websocket.disconnect"}
        pcm = await self._inbound_queue.get()
        if pcm is None:  # sentinel pushed by close()
            return {"type": "websocket.disconnect"}
        return {"type": "websocket.receive", "bytes": pcm}

    async def send_bytes(self, data: bytes):
        if self.outbound_callback:
            self.outbound_callback(data)

    async def send_text(self, data: str):
        # our serializer never emits text frames; kept as a safe no-op
        pass

    async def close(self, code: int = 1000):
        self.client_state = WebSocketState.DISCONNECTED
        self.application_state = WebSocketState.DISCONNECTED
        self._inbound_queue.put_nowait(None)  # unblock a pending .receive()
