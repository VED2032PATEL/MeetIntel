import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Permission, ProviderUsage
from app.services.ai.policy import PolicyDenied, ProviderPolicy


def configured(settings, engine, **updates):
    options = dict(ai_provider="online", allow_cloud_processing=True,
                   gemini_max_requests_per_day=10, gemini_max_requests_per_minute=10,
                   gemini_max_audio_minutes_per_day=10,
                   gemini_free_tier_confirmed=True, gemini_api_key=SecretStr("test-only"),
                   transcription_provider="auto", live_transcription_provider="auto",
                   allow_cloud_text=True, allow_cloud_audio=True, allow_cloud_live_audio=True,
                   allow_cloud_documents=True)
    options.update(updates)
    return ProviderPolicy(settings.model_copy(update=options), engine)


@pytest.mark.parametrize(("service", "scope"), [("batch", "audio"), ("live", "live_audio"),
                                                ("generation", "text"), ("generation", "documents")])
def test_permissions_are_independent(engine, settings, service, scope):
    p = configured(settings, engine)
    with Session(engine) as db, db.begin():
        db.add_all(Permission(scope=name, allowed=name != scope)
                   for name in ("audio", "live_audio", "text", "documents"))
    with pytest.raises(PolicyDenied):
        p.reserve(service, {scope})
    with Session(engine) as db:
        assert not db.scalars(select(ProviderUsage)).all()


def test_combined_content_needs_both_permissions(engine, settings):
    with Session(engine) as db, db.begin():
        db.add(Permission(scope="text", allowed=True))
    p = configured(settings, engine)
    with pytest.raises(PolicyDenied):
        p.reserve("generation", {"text", "documents"})
    p.reserve("generation", {"text"})


@pytest.mark.parametrize("updates", [
    {"ai_provider": "offline"}, {"allow_cloud_processing": False}, {"allow_cloud_audio": False},
    {"gemini_free_tier_confirmed": False}, {"gemini_api_key": SecretStr("")},
    {"gemini_transcription_model": "other"}, {"transcription_provider": "local"},
])
def test_independent_cloud_gates(engine, settings, updates):
    with Session(engine) as db, db.begin():
        db.add(Permission(scope="audio", allowed=True))
    with pytest.raises(PolicyDenied):
        configured(settings, engine, **updates).reserve("batch", {"audio"})


def test_offline_and_automatic_fallback(engine, settings):
    def forbidden():
        pytest.fail("Cloud was called without permission")

    p = ProviderPolicy(settings, engine)
    assert p.dispatch("batch", {"audio"}, lambda: "local", forbidden) == "local"
    p = configured(settings, engine, ai_provider="automatic")
    assert p.dispatch("generation", {"text"}, lambda: "local", forbidden) == "local"
    with Session(engine) as db, db.begin():
        db.add(Permission(scope="text", allowed=True))

    def unavailable():
        raise ConnectionError

    assert p.dispatch("generation", {"text"}, lambda: "local", unavailable) == "local"


def test_quota_reservation_and_live_revocation(engine, settings):
    with Session(engine) as db, db.begin():
        db.add(Permission(scope="live_audio", allowed=True))
    p = configured(settings, engine, gemini_max_live_minutes_per_day=1, gemini_max_requests_per_minute=1)
    usage = p.reserve("live", {"live_audio"})
    p.reserve("live", {"live_audio"}, 60, usage)
    with pytest.raises(PolicyDenied):
        p.reserve("live", {"live_audio"}, 1, usage)
    with pytest.raises(PolicyDenied):
        p.reserve("live", {"live_audio"})
    with Session(engine) as db, db.begin():
        db.scalar(select(Permission)).allowed = False
    with pytest.raises(PolicyDenied):
        p.reserve("live", {"live_audio"}, 0, usage)
