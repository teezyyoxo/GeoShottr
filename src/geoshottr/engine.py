"""One capture pipeline for watched, plugin and direct images."""

import fnmatch
import os
import time
from dataclasses import dataclass
from itertools import count
from pathlib import Path
from queue import Empty, Full, Queue
from threading import Event, Lock, Thread

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer
from watchdog.observers.polling import PollingObserver

from .config import Settings
from .diagnostics import log
from .domain import Fix, Positions
from .export import ExportError, Incomplete, export
from .flights import FlightBook


@dataclass
class Job:
    path: Path
    fix: Fix
    number: int
    dest: str = ""
    temporary: bool = False
    mode: str = ""
    queued: float = 0.0

    def cleanup(self):
        if self.temporary:
            try:
                self.path.unlink(missing_ok=True)
                self.path.parent.rmdir()
            except OSError:
                log.warning("job=%s stage=temporary cleanup failed", self.number)


def identity(p):
    st = p.stat()
    return st.st_ino, st.st_size, st.st_mtime_ns


class Watch(FileSystemEventHandler):
    def __init__(self, engine, folder):
        self.engine = engine
        self.folder = folder

    def on_created(self, event):
        if not event.is_directory:
            self.engine.detect(Path(os.fsdecode(event.src_path)), self.folder)

    def on_moved(self, event):
        if not event.is_directory:
            self.engine.detect(Path(os.fsdecode(event.dest_path)), self.folder)


class Engine:
    def __init__(self, settings: Settings, emit):
        self.config = settings
        self.emit = emit
        self.flights = FlightBook(settings, emit)
        self.positions = Positions(self.flights.observe)
        # Providers can identify a running simulator before it sends a position.
        self.detected = {"msfs": "", "xp": ""}
        self.stop = Event()
        self.watching = Event()
        self.paused = False
        self.queue: Queue[Job] = Queue(64)
        self.seq = count(1)
        self.threads: list[Thread] = []
        self.lock = Lock()
        self.seen: dict[Path, tuple] = {}
        self.last = {"msfs": "No shots yet", "xp": "No shots yet"}
        self.pending: dict[Path, tuple[float, Fix, list[Path]]] = {}
        self.windows = None
        self.plugin_port = 0
        self.last_direct = 0.0
        self.retry_job: Job | None = None
        self.last_error = ""
        self.last_warning = 0.0

    def spawn(self, name, func):
        thread = Thread(target=func, name=name, daemon=True)
        self.threads.append(thread)
        thread.start()

    def start(self):
        from .providers import providers

        for i in range(2):
            self.spawn(f"export-{i}", self.worker)
        self.spawn("folders", self.watch)
        self.spawn("flights", self.sync_flights)
        providers(self)

    def sync_flights(self):
        while not self.stop.wait(2):
            self.flights.flush()

    def shutdown(self):
        self.stop.set()
        for t in self.threads:
            t.join()
        self.flights.flush()

    def pause(self, value):
        self.paused = value
        self.emit("pause", value)
        log.info("stage=monitor paused=%s", value)

    def alert(self, message):
        now = time.monotonic()
        if message != self.last_error or now - self.last_warning > 30:
            log.warning("stage=monitor %s", message)
            self.last_warning = now
        self.last_error = message
        self.emit("error", message)

    def queue_job(self, job):
        if self.stop.is_set():
            job.cleanup()
            return False
        job.queued = time.monotonic()
        if not job.mode:
            job.mode = self.config.mode
        try:
            self.queue.put_nowait(job)
        except Full:
            job.cleanup()
            if not job.temporary:
                self.retry_job = job
            self.last[job.fix.sim] = "Export queue full"
            self.alert(
                "Queue full. Take another screenshot when space is available."
                if job.temporary
                else "Queue full. Original kept. Retry the latest shot when space is available."
            )
            return False
        self.last[job.fix.sim] = "Saving…"
        log.info(
            "job=%d provider=%s session=%d age_ms=%.0f depth=%d",
            job.number,
            job.fix.sim,
            self.positions.sessions.get(job.fix.sim, 0),
            1000 * (time.monotonic() - job.fix.at),
            self.queue.qsize(),
        )
        return True

    def retry(self):
        job = self.retry_job
        if job and not self.paused and self.queue_job(job):
            log.info("job=%d stage=retry", job.number)
            self.retry_job = None

    def detect(self, path, folder, reconcile=False):
        _, owner, pattern = folder
        if path.suffix.lower() not in (".png", ".jpg", ".jpeg") or not fnmatch.fnmatch(
            path.name.lower(), pattern.lower() or "*"
        ):
            return
        try:
            if path.is_symlink() or not path.is_file():
                return
            key = identity(path)
            now = time.monotonic()
            stamp = path.stat()
        except OSError:
            return
        with self.lock:
            old = self.seen.get(path)
            self.seen[path] = key
            if old == key:
                return
            if old and old[0] == key[0] and key[2] - old[2] < 15_000_000_000:
                return
        if self.paused or self.stop.is_set():
            return
        if not self.config.active(owner):
            return
        sim = self.config.sim if owner == "auto" else owner
        # mtime can precede creation for imports. Do not tag historical files.
        age = time.time() - stamp.st_mtime
        if age > 15 or age < -3:
            return
        created = getattr(stamp, "st_birthtime", None)
        delay = time.time() - created if created else age
        at = now - delay if 0 <= delay < 10 else now
        if reconcile and delay > 10:
            return
        if (sim.startswith("xp") or sim == "auto") and self.pending:
            with self.lock:
                pending = self.pending.get(path.parent.resolve())
                if pending and 0 <= now - pending[0] < 5:
                    pending[2].append(path)
                    return
        fix = self.positions.nearest(sim, at)
        if fix and fix.edition and not self.config.allows(fix.edition):
            return
        if fix is None:
            self.alert("No unique, fresh position at capture time. Original kept.")
            return
        self.queue_job(Job(path, fix, next(self.seq)))

    def watch(self):
        observer = PollingObserver(timeout=2) if self.config.polling else Observer()
        active = {}
        warned = set()
        observer.start()
        try:
            while not self.stop.is_set():
                for folder in self.config.folders:
                    if not self.config.active(folder[1]):
                        continue
                    path = Path(folder[0])
                    try:
                        if not path.is_dir():
                            raise FileNotFoundError()
                        if path not in active:
                            with self.lock:
                                for p in path.iterdir():
                                    if p.suffix.lower() in (".png", ".jpeg", ".jpg"):
                                        self.seen[p] = identity(p)
                            active[path] = observer.schedule(
                                Watch(self, folder), str(path), recursive=False
                            )
                            warned.discard(path)
                        elif not self.config.polling:
                            # A reconciliation scan covers dropped native events. Stat only recent files.
                            cutoff = time.time() - 15
                            with os.scandir(path) as entries:
                                for entry in entries:
                                    if entry.name.lower().endswith((".png", ".jpeg", ".jpg")):
                                        try:
                                            if entry.stat(follow_symlinks=False).st_mtime >= cutoff:
                                                self.detect(Path(entry.path), folder, True)
                                        except FileNotFoundError:
                                            continue
                    except OSError:
                        if path in active:
                            observer.unschedule(active.pop(path))
                        if path not in warned:
                            self.alert("A monitored folder is unavailable. Retrying automatically.")
                            warned.add(path)
                self.watching.set()
                self.stop.wait(5 if warned else 10)
        finally:
            observer.stop()
            observer.join()

    def worker(self):
        while not self.stop.is_set() or not self.queue.empty():
            try:
                job = self.queue.get(timeout=0.2)
            except Empty:
                continue
            try:
                self.process(job)
            except Exception as error:
                self.last[job.fix.sim] = "Export failed"
                if not job.temporary:
                    self.retry_job = job
                log.error("job=%s stage=export failure=%s", job.number, type(error).__name__)
                message = (
                    str(error)
                    if isinstance(error, ExportError)
                    else "Cannot save screenshot. Check the source, permissions and free disk space."
                )
                self.alert(message)
            finally:
                job.cleanup()
                self.queue.task_done()

    def process(self, job):
        root = Path(job.dest or self.config.dest or job.path.parent / "Geotagged")
        dest = self.flights.begin(job.fix, root)
        try:
            self.write_capture(job, dest)
        finally:
            self.flights.finish()

    def write_capture(self, job, dest):
        start = time.monotonic()

        if job.queued:
            log.info("job=%d queue_ms=%.0f", job.number, 1000 * (start - job.queued))
        retries = 0

        def saved(path, size):
            if path.suffix == ".png" and (job.mode or self.config.mode) == "both":
                job.mode = "jpeg"
            self.flights.record(job.fix, path)
            self.emit("saved", (path, job.fix, size))
            log.info(
                "job=%d format=%s size=%dx%d elapsed_ms=%.0f",
                job.number,
                path.suffix,
                *size,
                (time.monotonic() - start) * 1000,
            )

        while True:
            try:
                if not job.temporary:
                    before = identity(job.path)
                    self.stop.wait(0.15)
                    if not before[1] or before != identity(job.path):
                        raise Incomplete("Source is still being written")
                make, model = self.config.camera()
                export(
                    job.path,
                    job.fix,
                    dest,
                    mode=job.mode or self.config.mode,
                    template=self.config.template,
                    model=model,
                    make=make,
                    captions=self.config.captions,
                    caption_template=self.config.caption_template,
                    private=self.config.private,
                    places=self.config.places,
                    replace=self.config.replace,
                    on_saved=saved,
                )
                self.last[job.fix.sim] = "Saved with GPS"
                return
            except (Incomplete, PermissionError, FileNotFoundError) as exc:
                retries += 1
                if retries in (1, 5, 15):
                    log.info("job=%d retry=%d reason=%s", job.number, retries, type(exc).__name__)
                if self.stop.is_set() or time.monotonic() - start > 15:
                    raise
                self.stop.wait(0.25)
