import time

from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.main import create_app


def test_offline_runtime_and_durable_job(settings):
    app = create_app(settings)
    headers = {"X-MeetIntel": "workspace"}
    with TestClient(app, base_url="http://localhost") as client:
        assert client.get("/api/health").json()["status"] == "ok"
        d = client.get("/api/diagnostics").json()
        assert d["mode"] == "offline" and d["foreign_keys"] and d["journal"] == "wal"
        assert not d["key_configured"] and not d["cloud_enabled"]
        assert client.get("/api/library/documents").json() == {"items": [], "total": 0}
        assert client.post("/api/jobs/database-check").status_code == 403
        job_id = client.post("/api/jobs/database-check", headers=headers).json()["id"]
        for _ in range(100):
            job = client.get("/api/jobs").json()[0]
            if job["state"] == "completed":
                break
            time.sleep(.04)
        assert job["progress"] == 100 and job["id"] == job_id
        assert client.post(f"/api/jobs/{job_id}/retry", headers=headers).status_code == 409
    with TestClient(create_app(settings), base_url="http://localhost") as client:
        assert client.get("/api/jobs").json()[0]["state"] == "completed"


def test_diagnostics_allowlist_and_consent(settings):
    secret = "test-private-value"
    s = settings.model_copy(update={"gemini_api_key": SecretStr(secret), "hf_token": SecretStr(secret)})
    with TestClient(create_app(s), base_url="http://localhost") as client:
        headers = {"X-MeetIntel": "workspace"}
        client.put("/api/permissions/text", headers=headers, json={"allowed": True}).raise_for_status()
        response = client.get("/api/diagnostics")
        assert secret not in response.text
        assert response.json()["permissions"]["text"] == {"enabled": False, "granted": True}
        assert not response.json()["permissions"]["audio"]["granted"]
        assert client.get("/api/diagnostics", headers={"Host": "example.org"}).status_code == 400
