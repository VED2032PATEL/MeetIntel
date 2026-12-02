"""Stream only the pinned public JFK clip through the running Phase 3 WebSocket."""

import argparse
import asyncio
import json
import struct
import tempfile
import wave
from hashlib import sha256
from pathlib import Path
from time import monotonic

import httpx
from websockets.asyncio.client import connect
from smoke_speech import DIGEST, ROOT, Settings
from app.services.transcription.media import normalize


async def smoke(provider, authorized):
    if provider == "cloud" and not authorized:
        raise SystemExit("Cloud smoke requires --authorize-google-live.")
    source = ROOT / ".local/jfk.flac"
    if not source.is_file() or sha256(source.read_bytes()).hexdigest() != DIGEST:
        raise SystemExit(
            "Prepare the public fixture with scripts/smoke_speech.py --prepare-only."
        )
    base = f"http://127.0.0.1:{Settings().port}"
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "public.wav"
        normalize(source, wav, "flac", 60)
        with httpx.Client(base_url=base, trust_env=False) as client:
            res = client.post(
                "/api/live",
                headers={"X-MeetIntel": "workspace"},
                json={
                    "provider": provider,
                    "model": "tiny",
                    "live_consent": authorized,
                    "participant_permission": authorized,
                },
            )
            res.raise_for_status()
            session = res.json()
        uri = base.replace("http://", "ws://") + "/api/live/" + session["session_id"]
        async with connect(uri, origin=base, proxy=None) as ws:
            finals = []

            async def read():
                async for message in ws:
                    event = json.loads(message)
                    if event["type"] == "error":
                        raise RuntimeError(event["message"])
                    if event["type"] == "final":
                        finals.append(event["text"])
                    if event["type"] == "end":
                        return

            receiver = asyncio.create_task(read())
            try:
                with wave.open(str(wav), "rb") as audio:
                    seq = start = 0
                    while data := audio.readframes(session["frame_ms"] * 16):
                        if receiver.done():
                            receiver.result()
                            raise RuntimeError("Live session ended early.")
                        await ws.send(
                            struct.pack("<IId", seq, start, monotonic() * 1000) + data
                        )
                        seq += 1
                        start += len(data) // 2
                        await asyncio.sleep(len(data) / 32000)
                await ws.send(json.dumps({"type": "end"}))
                await asyncio.wait_for(receiver, 45)
            finally:
                receiver.cancel()
                await asyncio.gather(receiver, return_exceptions=True)
            if not finals:
                raise RuntimeError("The provider did not return a finalized caption.")
            print(
                f"{provider} live produced {len(finals)} finalized captions from the pinned public clip."
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("local", "cloud"), default="local")
    parser.add_argument(
        "--authorize-google-live",
        action="store_true",
        help="Stream the checked public fixture to Google.",
    )
    args = parser.parse_args()
    asyncio.run(smoke(args.provider, args.authorize_google_live))
