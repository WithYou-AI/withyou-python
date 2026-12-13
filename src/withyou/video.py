from __future__ import annotations

import asyncio
import json
from urllib.parse import urlsplit

import websockets


async def frames_of(player_url: str, streamer_id: str, frames: asyncio.Queue) -> None:
    try:
        from aiortc import RTCConfiguration, RTCIceServer, RTCPeerConnection, RTCSessionDescription
        from aiortc.sdp import candidate_from_sdp

        from aiortc.codecs.h264 import H264Decoder

    except ImportError as error:
        raise RuntimeError('Video needs the extra packages: pip install "withyou[video]"') from error

    if not getattr(H264Decoder, "skips_empty", False):
        decode = H264Decoder.decode
        H264Decoder.decode = lambda self, encoded: decode(self, encoded) if encoded.data else []
        H264Decoder.skips_empty = True

    url = urlsplit(player_url)
    peer = None
    readers: list[asyncio.Task] = []

    async def read(track) -> None:
        while True:
            frame = await track.recv()

            if track.kind != "video":
                continue

            if frames.full():
                frames.get_nowait()

            frames.put_nowait(frame)

    try:
        async with websockets.connect(f"{'wss' if url.scheme == 'https' else 'ws'}://{url.netloc}", max_size=None) as signalling:
            async for raw in signalling:
                message = json.loads(raw)
                kind = message.get("type")

                if kind == "config":
                    servers = (message.get("peerConnectionOptions") or {}).get("iceServers") or []
                    peer = RTCPeerConnection(RTCConfiguration([RTCIceServer(urls=server["urls"], username=server.get("username"), credential=server.get("credential")) for server in servers]))
                    peer.on("track", lambda track: readers.append(asyncio.create_task(read(track))))
                    await signalling.send(json.dumps({"type": "listStreamers"}))

                elif kind == "streamerList":
                    await signalling.send(json.dumps({"type": "subscribe", "streamerId": streamer_id}))

                elif kind == "ping":
                    await signalling.send(json.dumps({"type": "pong", "time": message.get("time")}))

                elif kind == "offer" and peer is not None:
                    await peer.setRemoteDescription(RTCSessionDescription(message["sdp"], "offer"))
                    await peer.setLocalDescription(await peer.createAnswer())
                    await signalling.send(json.dumps({"type": "answer", "sdp": peer.localDescription.sdp}))

                elif kind == "iceCandidate" and peer is not None and (message.get("candidate") or {}).get("candidate"):
                    candidate = candidate_from_sdp(message["candidate"]["candidate"].split(":", 1)[1])
                    candidate.sdpMid = message["candidate"].get("sdpMid")
                    candidate.sdpMLineIndex = message["candidate"].get("sdpMLineIndex")
                    await peer.addIceCandidate(candidate)

    finally:
        for reader in readers:
            reader.cancel()

        if peer is not None:
            await peer.close()
