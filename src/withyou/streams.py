from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlencode

import websockets

from withyou.errors import WithYouError


LISTEN_RATE = 16000
SPEECH_RATE = 24000
LISTEN_TAIL_S = 3.0
SPEECH_TAIL_S = 1.0


async def stream_of(source: Any) -> AsyncIterator[Any]:
    if isinstance(source, (str, bytes, dict)):
        yield source

    elif hasattr(source, "__aiter__"):
        async for item in source:
            yield item

    else:
        for item in source:
            yield item
            await asyncio.sleep(0)


def failed(event: dict) -> WithYouError:
    return WithYouError(int(event.get("status") or 500), str(event.get("detail") or "The stream failed."))


class Streams:
    api_key: str
    base_url: str

    def socket(self, path: str, **query: Any):
        address = self.base_url.replace("https://", "wss://", 1).replace("http://", "ws://", 1) + path
        chosen = {name: value for name, value in query.items() if value}

        return websockets.connect(f"{address}?{urlencode(chosen)}" if chosen else address, additional_headers={"Authorization": f"Bearer {self.api_key}"}, max_size=None)

    async def listen_stream(self, audio: Any, language: str = "en") -> AsyncIterator[dict]:
        async with self.socket("/public/listen/stream", language=language) as socket:

            async def send() -> None:
                async for piece in stream_of(audio):
                    await socket.send(piece)

                await asyncio.sleep(LISTEN_TAIL_S)
                await socket.close()

            sender = asyncio.create_task(send())

            try:
                async for raw in socket:
                    event = json.loads(raw)

                    if event["type"] == "error":
                        raise failed(event)

                    if event["type"] in ("partial", "final"):
                        yield {"text": event["text"], "language": event["language"], "final": event["type"] == "final"}

            finally:
                sender.cancel()

    async def chat_stream(self, avatar: str, heard: Any, reasoning: str | None = None, timezone: str | None = None) -> AsyncIterator[dict]:
        async with self.socket("/public/chat/stream", avatar=avatar, reasoning=reasoning, timezone=timezone) as socket:
            waiting = {"count": 0, "sent": False}

            async def send() -> None:
                async for block in stream_of(heard):
                    text = block if isinstance(block, str) else block["text"] if block.get("final", True) else ""

                    if text.strip():
                        waiting["count"] += 1
                        await socket.send(json.dumps({"message": text}))

                waiting["sent"] = True

                if not waiting["count"]:
                    await socket.close()

            sender = asyncio.create_task(send())

            try:
                async for raw in socket:
                    event = json.loads(raw)

                    if event["type"] == "block":
                        yield {"text": event["text"], "emotion": event["emotion"], "language": event["language"], "last": False}

                    if event["type"] == "done":
                        yield {"text": "", "emotion": event["emotion"], "language": event["language"], "last": True, "reply": event["reply"], "credits": event["credits"]}

                    if event["type"] in ("done", "cancelled", "error"):
                        waiting["count"] -= 1

                    if event["type"] == "error":
                        raise failed(event)

                    if waiting["sent"] and not waiting["count"]:
                        break

            finally:
                sender.cancel()

    async def speak_stream(self, reply: Any, voice: str = "voice_default") -> AsyncIterator[dict]:
        async with self.socket("/public/speak/stream", voice=voice) as socket:
            waiting = {"count": 0, "open": False, "sent": False}

            async def send() -> None:
                async for block in stream_of(reply):
                    block = {"text": block, "last": True} if isinstance(block, str) else block
                    text = str(block.get("text") or "")

                    if text.strip() and not waiting["open"]:
                        waiting["open"] = True
                        waiting["count"] += 1

                    if waiting["open"]:
                        await socket.send(json.dumps({"text": text, "emotion": block.get("emotion"), "language": block.get("language"), "last": bool(block.get("last"))}))

                    if block.get("last"):
                        waiting["open"] = False

                if waiting["open"]:
                    await socket.send(json.dumps({"end": True}))

                waiting["sent"] = True

                if not waiting["count"]:
                    await socket.close()

            sender = asyncio.create_task(send())
            speech = {"sample_rate": SPEECH_RATE, "emotion": "neutral"}

            try:
                async for raw in socket:
                    if isinstance(raw, bytes):
                        yield {"audio": raw, **speech, "last": False}
                        continue

                    event = json.loads(raw)

                    if event["type"] == "error":
                        raise failed(event)

                    if event["type"] == "start":
                        speech = {"sample_rate": event["sample_rate"], "emotion": event["emotion"]}

                    if event["type"] == "end":
                        waiting["count"] -= 1
                        yield {"audio": b"", **speech, "last": True}

                    if waiting["sent"] and not waiting["count"]:
                        break

            finally:
                sender.cancel()

    async def avatar_stream(self, avatar: str, voice: Any = ()) -> AsyncIterator[Any]:
        from withyou.video import frames_of

        async with self.socket("/public/avatar/stream", avatar=avatar) as socket:
            frames: asyncio.Queue = asyncio.Queue(maxsize=4)
            playing = {"until": 0.0, "open": False}

            async def send() -> None:
                async for block in stream_of(voice):
                    if block.get("audio"):
                        if not playing["open"]:
                            playing["open"] = True
                            await socket.send(json.dumps({"type": "start", "sample_rate": block.get("sample_rate", SPEECH_RATE), "emotion": block.get("emotion")}))

                        await socket.send(block["audio"])
                        playing["until"] = max(playing["until"], time.monotonic()) + len(block["audio"]) / 2 / block.get("sample_rate", SPEECH_RATE)

                    if block.get("last") and playing["open"]:
                        playing["open"] = False
                        await socket.send(json.dumps({"type": "end"}))

                await asyncio.sleep(max(0.0, playing["until"] - time.monotonic()) + SPEECH_TAIL_S)
                await frames.put(None)

            async def receive() -> None:
                video = None

                try:
                    async for raw in socket:
                        event = json.loads(raw)

                        if event["type"] == "error":
                            await frames.put(failed(event))

                        if event["type"] == "video" and video is None:
                            video = asyncio.create_task(frames_of(event["player_url"], event["streamer_id"], frames))
                            video.add_done_callback(lambda task: frames.put_nowait(task.exception()) if not task.cancelled() and task.exception() and not frames.full() else None)

                finally:
                    if video is not None:
                        video.cancel()

            receiver = asyncio.create_task(receive())
            sender: asyncio.Task | None = None

            try:
                while (frame := await frames.get()) is not None:
                    if isinstance(frame, Exception):
                        raise frame

                    if sender is None:
                        sender = asyncio.create_task(send())

                    yield frame

            finally:
                receiver.cancel()

                if sender is not None:
                    sender.cancel()

    async def conversation(self, avatar: str, said: Any, reasoning: str | None = None, timezone: str | None = None, on_event: Any = None) -> AsyncIterator[Any]:
        from withyou.video import frames_of

        async with self.socket("/public/conversation/stream", avatar=avatar, reasoning=reasoning, timezone=timezone) as socket:
            frames: asyncio.Queue = asyncio.Queue(maxsize=4)
            ready = asyncio.Event()

            async def send() -> None:
                await ready.wait()

                async for piece in stream_of(said):
                    await socket.send(json.dumps({"message": piece}) if isinstance(piece, str) else piece)

            async def receive() -> None:
                video = None

                try:
                    async for raw in socket:
                        event = json.loads(raw)

                        if event["type"] == "error":
                            await frames.put(failed(event))

                        if event["type"] == "ready":
                            ready.set()

                        if event["type"] == "video" and video is None:
                            video = asyncio.create_task(frames_of(event["player_url"], event["streamer_id"], frames))
                            video.add_done_callback(lambda task: frames.put_nowait(task.exception()) if not task.cancelled() and task.exception() and not frames.full() else None)

                        if on_event is not None and event["type"] in ("status", "heard", "speaking", "reply"):
                            on_event(event)

                finally:
                    if video is not None:
                        video.cancel()

                    await frames.put(None)

            tasks = [asyncio.create_task(receive()), asyncio.create_task(send())]

            try:
                while (frame := await frames.get()) is not None:
                    if isinstance(frame, Exception):
                        raise frame

                    yield frame

            finally:
                for task in tasks:
                    task.cancel()
