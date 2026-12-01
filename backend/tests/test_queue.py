from concurrent.futures import ThreadPoolExecutor
from threading import Event, Thread

from sqlalchemy.orm import Session

from app.core.resources import ResourceManager
from app.models import Job
from app.workers.queue import Queue
from app.workers.runner import Worker


def test_claim_cancel_retry_and_stale_completion(engine):
    q = Queue(engine)
    job_id = q.submit("database_check", {}, max_attempts=2)
    with ThreadPoolExecutor(4) as pool:
        claims = list(pool.map(lambda _: q.claim(), range(4)))
    first, = [job for job in claims if job]
    assert q.progress(first, 38) and not q.progress(first, 10)
    assert q.cancel(job_id) and q.retry(job_id)
    second = q.claim()
    q.finish(first)
    with Session(engine) as db:
        assert db.get(Job, job_id).state == "processing"
    q.finish(second, "Test failure")
    assert not q.retry(job_id)
    with Session(engine) as db:
        assert db.get(Job, job_id).error == "Test failure"


def test_restart_preserves_waiting_and_marks_abandoned(engine):
    q = Queue(engine)
    abandoned = q.submit("database_check", {})
    q.claim()
    queued = q.submit("database_check", {})
    q.recover()
    with Session(engine) as db:
        assert db.get(Job, abandoned).state == "interrupted"
        assert db.get(Job, queued).state == "queued"
    assert q.retry(abandoned)


def test_local_workloads_share_one_slot(tmp_path):
    first, second = ResourceManager(tmp_path), ResourceManager(tmp_path)
    acquired = Event()

    def contender():
        with second.acquire():
            acquired.set()

    with first.acquire(), first.acquire():
        thread = Thread(target=contender)
        thread.start()
        assert not acquired.wait(0.15)
    thread.join(2)
    assert acquired.is_set()


def test_second_worker_cannot_recover_active_work(engine, settings):
    import pytest
    from filelock import Timeout

    resources = ResourceManager(settings.data_dir)
    first = Worker(engine, engine.url.database, resources)
    second = Worker(engine, engine.url.database, resources)
    first.start()
    try:
        with pytest.raises(Timeout):
            second.start()
    finally:
        first.stop()
