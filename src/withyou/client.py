from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import requests

from withyou.errors import WithYouError


BASE_URL = "https://withyou-ai.com/api/v1"
TIMEOUT_S = 120


class WithYou:
    def __init__(self, api_key: str | None = None, base_url: str = BASE_URL, timeout: float = TIMEOUT_S) -> None:
        self.api_key = api_key or os.environ.get("WITHYOU_API_KEY", "")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()

        if not self.api_key:
            raise ValueError("Pass api_key or set the WITHYOU_API_KEY environment variable.")

    def request(self, method: str, path: str, **options: Any) -> requests.Response:
        response = self.session.request(method, f"{self.base_url}{path}", headers={"Authorization": f"Bearer {self.api_key}"}, timeout=self.timeout, **options)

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

    def chat(self, avatar: str, message: str, timezone: str | None = None) -> dict:
        payload = {"avatar": avatar, "message": message}

        if timezone:
            payload["timezone"] = timezone

        return self.request("POST", "/public/chat", json=payload).json()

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
