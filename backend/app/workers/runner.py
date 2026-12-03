from threading import Event, Thread
from time import monotonic

from filelock import FileLock
from sqlalchemy import text

from app.workers.queue import Queue
from app.services.transcription.errors import TranscriptionError


class Worker:
    def __init__(self, engine, database_path, resources):
        self.engine = engine
        self.queue = Queue(engine)
        self.resources = resources
        self.owner = FileLock(str(database_path) + ".worker.lock", thread_local=False)
        self.stop_event = Event()
        self.thread = Thread(target=self.run, name="meetintel-worker", daemon=True)
        self.handlers = {"database_check": self.database_check}
        self.job_handlers = {}
        self.maintenance = None
        self.transcribe = None
        self.diarize = None
        self.recover_files = None

    def start(self):
        self.owner.acquire(timeout=0)
        try:
            self.queue.recover()
            if self.recover_files:
                self.recover_files()
            self.thread.start()
        except BaseException:
            self.owner.release()
            raise

    def stop(self):
        self.stop_event.set()
        self.thread.join()
        self.owner.release()

    def database_check(self, payload, progress):
        if not progress(10):
            return
        with self.engine.connect() as conn:
            result = conn.execute(text("PRAGMA quick_check")).scalars().all()
            if result != ["ok"] or conn.execute(text("PRAGMA foreign_key_check")).first():
                raise ValueError("Database integrity check failed")

    def run(self):
        next_check = monotonic() + 4
        while not self.stop_event.is_set():
            job = self.queue.claim()
            if job is None:
                if self.maintenance and monotonic() >= next_check:
                    self.maintenance()
                    next_check = monotonic() + 5
                self.stop_event.wait(0.3)
                continue
            handler = self.handlers.get(job.kind)
            if handler is None and job.kind not in {"transcribe", "diarize"} and job.kind not in self.job_handlers:
                self.queue.finish(job, "No handler is installed for this job type.")
                continue
            try:
                # Every local handler, including future OCR and diarization, enters here.
                with self.resources.acquire():
                    if self.queue.progress(job, 0):
                        if job.kind in self.job_handlers:
                            self.job_handlers[job.kind](job)
                        elif job.kind == "transcribe":
                            self.transcribe(job)
                        elif job.kind == "diarize":
                            self.diarize(job)
                        else:
                            handler(job.payload, lambda value: self.queue.progress(job, value))
                self.queue.finish(job)
            except TranscriptionError as exc:
                self.queue.finish(job, str(exc))
            except Exception as exc:
                # SDK errors may contain private input, URLs, paths or credentials.
                self.queue.finish(job, f"Handler failed ({type(exc).__name__}).")
