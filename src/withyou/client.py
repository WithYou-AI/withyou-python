from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

import requests

from withyou.errors import WithYouError
from withyou.streams import Streams


BASE_URL = "https://withyou-ai.com/api/v1"
TIMEOUT_S = 120
KEEP_ALIVE_S = 45


class WithYou(Streams):
    def __init__(self, api_key: str | None = None, base_url: str = BASE_URL, timeout: float = TIMEOUT_S, buffer: int = 0) -> None:
        self.api_key = api_key or os.environ.get("WITHYOU_API_KEY", "")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()

        self.buffer = buffer
        self.closed = threading.Event()

        if not self.api_key:
            raise ValueError("Pass api_key or set the WITHYOU_API_KEY environment variable.")

        self.connection = self.connect()

        if buffer:
            threading.Thread(target=self.keep_buffer, daemon=True).start()

    def connect(self) -> dict:
        return self.request("PUT", "/public/buffer", json={"pods": self.buffer}).json()

    def keep_buffer(self) -> None:
        while not self.closed.wait(KEEP_ALIVE_S):
            try:
                self.connect()
            except Exception:
                continue

    def close(self) -> None:
        self.closed.set()

        if self.buffer:
            self.buffer = 0
            self.connect()

    def request(self, method: str, path: str, headers_extra: dict | None = None, **options: Any) -> requests.Response:
        response = self.session.request(method, f"{self.base_url}{path}", headers={"Authorization": f"Bearer {self.api_key}", **(headers_extra or {})}, timeout=self.timeout, **options)

        if response.status_code >= 400:
            raise WithYouError(response.status_code, self.reason(response))

        return response

    def reason(self, response: requests.Response) -> str:
        try:
            detail = response.json().get("detail")
        except ValueError:
            return response.text[:200] or response.reason

        if isinstance(detail, list) and detail:
            return str(detail[0].get("msg", detail[0]))

        return str(detail or response.reason)

    def avatars(self) -> list[dict]:
        return self.request("GET", "/public/avatars").json()["avatars"]

    def avatar_price(self) -> dict:
        listing = self.request("GET", "/public/avatars").json()

        return {"credits_per_hour": listing["credits_per_hour"], "usd_per_hour": listing["usd_per_hour"]}

    def listen(self, recording: str | Path | bytes, content_type: str = "audio/mpeg") -> dict:
        audio = recording if isinstance(recording, bytes) else Path(recording).read_bytes()

        return self.request("POST", "/public/listen", data=audio, headers_extra={"Content-Type": content_type}).json()

    def speak(self, text: str, voice: str = "voice_default", emotion: str | None = "neutral", language: str = "", save_to: str | Path | None = None) -> bytes:
        audio = self.request("POST", "/public/speak", json={"text": text, "voice": voice, "emotion": emotion or "neutral", "language": language}).content

        if save_to is not None:
            Path(save_to).write_bytes(audio)

        return audio

    def chat(self, avatar: str, message: str, timezone: str | None = None, reasoning: str | None = None) -> dict:
        payload = {"avatar": avatar, "message": message}

        if reasoning:
            payload["reasoning"] = reasoning

        if timezone:
            payload["timezone"] = timezone

        return self.request("POST", "/public/chat", json=payload).json()

    def reasoning(self) -> list[dict]:
        return self.request("GET", "/public/reasoning").json()["reasoning"]

    def voices(self) -> list[dict]:
        return self.request("GET", "/public/voices").json()["voices"]

    def voice_prices(self) -> dict:
        listing = self.request("GET", "/public/voices").json()

        return {"providers": listing["providers"], "speech_minutes_per_hour": listing["speech_minutes_per_hour"]}

    def add_voice(self, name: str, voice_id: str, provider: str = "elevenlabs") -> dict:
        return self.request("POST", "/public/voices", json={"name": name, "voice_id": voice_id, "provider": provider}).json()

    def delete_voice(self, voice: str) -> None:
        self.request("DELETE", f"/public/voices/{voice}")

    def voice_sample(self, voice: str = "voice_default", save_to: str | Path | None = None) -> bytes:
        audio = self.request("GET", f"/public/voices/{voice}/sample").content

        if save_to is not None:
            Path(save_to).write_bytes(audio)

        return audio

    def account(self) -> dict:
        return self.request("GET", "/public/account").json()

    def usage(self, days: int = 30, mode: str = "all", service: str = "all", this_key: bool = False) -> dict:
        return self.request("GET", "/public/usage", params={"days": days, "mode": mode, "service": service, "this_key": str(this_key).lower()}).json()
