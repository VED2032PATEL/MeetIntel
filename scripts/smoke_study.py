"""Opt-in provider smoke for a running workspace using a fixed, non-sensitive source."""

import argparse
from time import monotonic, sleep
import httpx


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--provider", choices=["ollama", "gemini"], required=True)
    p.add_argument("--authorize-google", action="store_true")
    p.add_argument("--port", type=int, default=8000)
    a = p.parse_args()
    google = a.provider == "gemini"
    if google != a.authorize_google:
        p.error("Gemini requires --authorize-google; Ollama uses local-only text.")
    sample = b"Water freezes at zero degrees Celsius at standard atmospheric pressure. Ice is less dense than liquid water."
    with httpx.Client(
        base_url=f"http://127.0.0.1:{a.port}/api",
        trust_env=False,
        headers={"X-MeetIntel": "workspace"},
        timeout=90,
    ) as c:

        def wait(jid):
            start = monotonic()
            while monotonic() - start < 600:
                job = c.get(f"/study/jobs/{jid}").raise_for_status().json()
                if job["state"] == "completed":
                    return job
                if job["state"] not in ("queued", "processing"):
                    raise RuntimeError(job["error"] or job["state"])
                sleep(0.4)
            raise TimeoutError("Timed out waiting for the verification job.")

        row = (
            c.post(
                "/documents",
                params={
                    "extension": "txt",
                    "title": "Water · provider verification",
                    "local_only": not google,
                },
                content=sample,
            )
            .raise_for_status()
            .json()
        )
        try:
            wait(row["job_id"])
            j = (
                c.post(
                    "/study/generate",
                    json={
                        "documents": [row["id"]],
                        "consent_documents": google,
                        "regenerate": True,
                    },
                )
                .raise_for_status()
                .json()
            )
            aid = wait(j["job_id"])["artifact_id"]
            result = c.get(f"/study/artifacts/{aid}").raise_for_status().json()
            if (
                result["provider"] != a.provider
                or not result["items"]
                or not result["links"]
            ):
                raise RuntimeError(
                    f"Expected {a.provider}; actual provider was {result['provider']}."
                )
            print(result["model"], len(result["items"]), "cited items")
        finally:
            c.delete(f"/documents/{row['id']}").raise_for_status()


if __name__ == "__main__":
    main()
