from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Job


def now():
    return datetime.now(UTC).replace(tzinfo=None)


class Queue:
    def __init__(self, engine):
        self.engine = engine

    def submit(self, kind: str, payload: dict, max_attempts: int = 3) -> int:
        with Session(self.engine) as db, db.begin():
            job = Job(kind=kind, payload=payload, max_attempts=max_attempts)
            db.add(job)
            db.flush()
            return job.id

    def claim(self):
        first = select(Job.id).where(Job.state == "queued").order_by(Job.id).limit(1).scalar_subquery()
        with Session(self.engine, expire_on_commit=False) as db, db.begin():
            return db.scalars(update(Job).where(Job.id == first, Job.state == "queued").values(
                state="processing", attempts=Job.attempts + 1, started_at=now(),
                progress=0, finished_at=None, error=None,
            ).returning(Job)).first()

    def recover(self):
        with self.engine.begin() as conn:
            conn.execute(update(Job).where(Job.state == "processing").values(
                state="interrupted", error="Worker stopped before completion.", finished_at=now(),
            ))

    def progress(self, job, percent: int):
        if not 0 <= percent < 100:
            raise ValueError("Running progress must be between 0 and 99")
        with self.engine.begin() as conn:
            return bool(conn.execute(update(Job).where(
                Job.id == job.id, Job.state == "processing", Job.attempts == job.attempts,
                Job.progress <= percent,
            ).values(progress=percent)).rowcount)

    def finish(self, job, error: str | None = None):
        fields = dict(state="failed" if error else "completed", error=error, finished_at=now())
        if error is None:
            fields["progress"] = 100
        with self.engine.begin() as conn:
            conn.execute(update(Job).where(Job.id == job.id, Job.state == "processing",
                                          Job.attempts == job.attempts).values(**fields))

    def cancel(self, job_id: int):
        with self.engine.begin() as conn:
            return bool(conn.execute(update(Job).where(
                Job.id == job_id, Job.state.in_(("queued", "processing")),
            ).values(state="cancelled", finished_at=now())).rowcount)

    def retry(self, job_id: int):
        with self.engine.begin() as conn:
            return bool(conn.execute(update(Job).where(
                Job.id == job_id, Job.state.in_(("failed", "interrupted", "cancelled")),
                Job.attempts < Job.max_attempts,
            ).values(state="queued", progress=0, started_at=None, finished_at=None, error=None)).rowcount)
