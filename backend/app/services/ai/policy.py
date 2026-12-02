from datetime import timedelta
from contextlib import contextmanager
from time import monotonic

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import Permission, ProviderUsage
from app.workers.queue import now

SCOPES = ("text", "audio", "live_audio", "documents")
MODELS = {"batch": "gemini-3.5-transcribe", "live": "gemini-3.5-transcribe-live",
          "generation": "gemini-3.5-flash-lite"}


class PolicyDenied(RuntimeError):
    pass


class BudgetExceeded(PolicyDenied):
    pass


class ProviderPolicy:
    def __init__(self, settings, engine):
        self.settings = settings
        self.engine = engine

    def check(self, db, service, scopes):
        s = self.settings
        if service == "batch" and None in (s.gemini_max_requests_per_minute, s.gemini_max_requests_per_day,
                                            s.gemini_max_audio_minutes_per_day):
            raise PolicyDenied("Configure minute, daily request and daily audio limits before cloud transcription.")
        model = {"batch": s.gemini_transcription_model, "live": s.gemini_live_model,
                 "generation": s.gemini_model}[service]
        preference = {"batch": s.transcription_provider, "live": s.live_transcription_provider,
                      "generation": "auto"}[service]
        required = {"batch": {"audio"}, "live": {"live_audio"}}.get(service)
        if required and scopes != required:
            raise PolicyDenied("Invalid audio scope.")
        if service == "generation" and (not scopes or not scopes <= {"text", "documents"}):
            raise PolicyDenied("Identify every text source before generation.")
        if (s.ai_provider == "offline" or preference == "local" or not s.allow_cloud_processing
                or not s.gemini_free_tier_confirmed or not s.gemini_api_key.get_secret_value()
                or model != MODELS[service]):
            raise PolicyDenied("Cloud service is unavailable under the current policy.")
        grants = set(db.scalars(select(Permission.scope).where(Permission.allowed.is_(True))))
        if any(scope not in grants or not getattr(s, f"allow_cloud_{scope}") for scope in scopes):
            raise PolicyDenied("Permission is required for each content type.")
        return model

    def reserve(self, service, scopes, seconds=0.0, usage_id=None):
        """Reserve provider attempts and audio before sending bytes, including live chunks."""
        s = self.settings
        with Session(self.engine) as db, db.begin():
            db.execute(text("BEGIN IMMEDIATE"))
            model = self.check(db, service, scopes)
            current = now()
            day = current - timedelta(days=1)
            if usage_id is None:
                for delta, cap in ((timedelta(minutes=1), s.gemini_max_requests_per_minute),
                                   (timedelta(days=1), s.gemini_max_requests_per_day)):
                    if cap is not None and db.scalar(select(func.count(ProviderUsage.id)).where(
                        ProviderUsage.created_at >= current - delta)) >= cap:
                        raise BudgetExceeded("Local request limit reached.")
            cap = {"batch": s.gemini_max_audio_minutes_per_day,
                   "live": s.gemini_max_live_minutes_per_day}.get(service)
            if cap is not None:
                used = db.scalar(select(func.coalesce(func.sum(ProviderUsage.audio_seconds), 0)).where(
                    ProviderUsage.service == service, ProviderUsage.created_at >= day))
                if used + seconds > cap * 60 or (service == "live" and usage_id is None and used >= cap * 60):
                    raise BudgetExceeded("Local audio limit reached.")
            if usage_id is None:
                record = ProviderUsage(model=model, service=service, audio_seconds=seconds, created_at=current)
                db.add(record)
            else:
                record = db.get(ProviderUsage, usage_id)
                if not record or record.service != service or record.created_at <= day:
                    raise PolicyDenied("Start a new live session.")
                record.audio_seconds += seconds
            db.flush()
            return record.id

    @contextmanager
    def measure(self, usage_id):
        start = monotonic()
        status = "success"
        try:
            yield
        except BaseException as exc:
            status = "quota_error" if getattr(exc, "code", None) == 429 or isinstance(exc, BudgetExceeded) else "error"
            raise
        finally:
            with Session(self.engine) as db, db.begin():
                row = db.get(ProviderUsage, usage_id)
                row.reported_usage = dict(row.reported_usage or {}, status=status, latency_seconds=monotonic()-start)

    def dispatch(self, service, scopes, local, cloud):
        """Select lazily so a denied request cannot instantiate a cloud client."""
        preference = {"batch": self.settings.transcription_provider,
                      "live": self.settings.live_transcription_provider, "generation": "auto"}[service]
        if self.settings.ai_provider == "offline" or preference == "local":
            return local()
        try:
            with Session(self.engine) as db:
                self.check(db, service, scopes)
            return cloud()
        except Exception:
            if self.settings.ai_provider != "automatic":
                raise
        return local()
