"""Exercise the running recording API using only the pinned public Whisper test clip."""

import argparse
from hashlib import sha256
import sys
from time import monotonic, sleep
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.config import ROOT, Settings

URL = "https://raw.githubusercontent.com/openai/whisper/6e3be77e1a105e59086e3e21ff5f609fd6fa89a5/tests/jfk.flac"
DIGEST = "63a4b1e4c1dc655ac70961ffbf518acd249df237e5a0152faae9a4a836949715"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=["local", "cloud"], default="local")
    parser.add_argument(
        "--authorize-google",
        action="store_true",
        help="Send only the verified public clip to Google.",
    )
    parser.add_argument(
        "--prepare-only", action="store_true", help="Cache the public test fixture."
    )
    args = parser.parse_args(argv)
    if args.provider == "cloud" and not args.authorize_google:
        parser.error(
            "Cloud smoke requires --authorize-google and existing workspace audio consent."
        )
    sample = ROOT / ".local/jfk.flac"
    sample.parent.mkdir(exist_ok=True)
    if not sample.exists():
        response = httpx.get(URL, timeout=60)
        response.raise_for_status()
        if sha256(response.content).hexdigest() != DIGEST:
            raise RuntimeError("Fixture checksum mismatch")
        sample.write_bytes(response.content)
    raw = sample.read_bytes()
    if sha256(raw).hexdigest() != DIGEST:
        raise RuntimeError(
            "Unexpected audio. Only the verified public test fixture is allowed."
        )
    if args.prepare_only:
        print("Public speech fixture verified.")
        return
    # The service process owns credentials and per-project quota accounting.
    with httpx.Client(
        base_url=f"http://127.0.0.1:{Settings().port}",
        trust_env=False,
        timeout=90,
        headers={"X-MeetIntel": "workspace"},
    ) as client:
        r = client.post(
            "/api/recordings",
            params=dict(
                title="JFK public speech · smoke test",
                extension="flac",
                provider=args.provider,
                cloud_consent=args.authorize_google,
                device="auto",
            ),
            content=raw,
        )
        r.raise_for_status()
        rid, jid = r.json()["id"], r.json()["job_id"]
        try:
            deadline = monotonic() + 600
            while monotonic() < deadline:
                job = client.get(f"/api/jobs/{jid}").raise_for_status().json()
                if job["state"] not in ("queued", "processing"):
                    break
                sleep(0.5)
            if job["state"] != "completed":
                raise RuntimeError(job["error"] or "Transcription did not complete.")
            tr = (
                client.get(f"/api/recordings/{rid}/transcript")
                .raise_for_status()
                .json()
            )
            words = [w for seg in tr["segments"] for w in seg["words"]]
            if not words or not tr["text"] or tr["status"] != "completed":
                raise RuntimeError(
                    "Expected a completed, word-timed speech transcript."
                )
            piece = client.get(
                f"/api/recordings/{rid}/playback", headers={"Range": "bytes=0-43"}
            )
            assert piece.status_code == 206 and piece.content.startswith(b"RIFF")
            print(
                f"{tr['provider']} / {tr['model']} / {tr['device'] or 'cloud'} · {len(words)} timed words"
            )
            if tr["fallback_reason"]:
                print(tr["fallback_reason"])
            for warning in tr["warnings"]:
                print(warning)
        finally:
            client.post(f"/api/jobs/{jid}/cancel")
            client.delete(f"/api/recordings/{rid}").raise_for_status()


if __name__ == "__main__":
    main()
