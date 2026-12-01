"""FLoemML iş kabulü, süreli veritabanı yuvaları ve iptal edilebilir alt süreç."""
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select

from ..process_limits import windows_job
from . import db
from .errors import ApiError

experiments, slots = db.forecast_experiments, db.forecast_slots
TIMEOUT = 90


def limit(name, default, maximum, minimum=1):
    value = int(os.environ.get("FLOEM_ML_" + name, default))
    if not minimum <= value <= maximum:
        raise ValueError(f"FLOEM_ML_{name} değeri {minimum}–{maximum} arasında olmalıdır.")
    return value


def event(c, key, action, actor=None, model=None, output_version=None):
    c.execute(db.forecast_events.insert().values(run_id=key, action=action, actor_id=actor, model=model,
                                                output_version=output_version))
    workspace = c.execute(select(db.workspaces.c.id, db.workspaces.c.organization_id,
                          experiments.c.dataset_id, experiments.c.version).select_from(experiments)
                          .join(db.prepared_datasets, experiments.c.dataset_id == db.prepared_datasets.c.id)
                          .join(db.workspaces).where(experiments.c.id == key)).first()
    if workspace:
        c.execute(db.service_audit.insert().values(action="ml_" + action, actor_id=actor,
                  organization_id=workspace.organization_id, workspace_id=workspace.id,
                  asset_id=workspace.dataset_id, version=workspace.version, identity_id=key, outcome="recorded"))


class ForecastJobs:
    def __init__(self, engine):
        self.engine = engine
        self.max_jobs = limit("MAX_JOBS", 2, 16)
        self.max_series = limit("MAX_SERIES", 64, 1024)
        self.memory_mb = limit("MEMORY_MB", 2048, 16384, 128)
        self.seconds = limit("TIMEOUT_SECONDS", TIMEOUT, 3600) if "FLOEM_ML_TIMEOUT_SECONDS" in os.environ else None
        self.pool = ThreadPoolExecutor(max_workers=self.max_jobs, thread_name_prefix="floemml")
        self.dispatch = lambda: None
        if self.max_jobs > 2:
            with engine.begin() as c:
                c.execute(slots.update().where(slots.c.id == 1).values(job=slots.c.job))
                present = set(c.scalars(select(slots.c.id)))
                for number in range(3, self.max_jobs + 1):
                    if number not in present:
                        c.execute(slots.insert().values(id=number))
        self.stopping = threading.Event()

    def close(self):
        self.stopping.set()
        self.pool.shutdown(wait=True)

    @staticmethod
    def reap(c):
        expired = select(slots.c.job).where(slots.c.expires <= db.now(), slots.c.job.is_not(None))
        abandoned = list(c.scalars(experiments.update().where(experiments.c.job.in_(expired)).values(
            status="failed", job=None, finished_at=db.now(), error="İşçi durdu veya süre sınırı aşıldı.")
            .returning(experiments.c.id)))
        for key in abandoned:
            event(c, key, "failed")
        c.execute(slots.update().where(slots.c.expires <= db.now()).values(job=None, expires=None))

    def reserve(self, c, key, preview):
        self.reap(c)
        job = uuid4().hex
        for slot in range(1, self.max_jobs + 1):
            if c.execute(slots.update().where(slots.c.id == slot, slots.c.job.is_(None)).values(
                    job=job, expires=db.now()+timedelta(seconds=(self.seconds or TIMEOUT)+10))).rowcount:
                c.execute(experiments.update().where(experiments.c.id == key).values(
                    job=job, status="previewing" if preview else "training", error="", finished_at=None))
                return job
        raise ApiError(429, "forecast_busy", f"{self.max_jobs} FLoemML iş yuvası dolu.")

    def start(self, key, job, task):
        try:
            self.pool.submit(self.run, key, job, task)
        except RuntimeError:
            self.finish(key, job, {"status":"failed", "error":"İşçi başlatılamadı."})

    def finish(self, key, job, values):
        with self.engine.begin() as c:
            changed = c.execute(experiments.update().where(experiments.c.id == key, experiments.c.job == job).values(
                job=None, finished_at=db.now(), **values)).rowcount
            if changed:
                event(c, key, values["status"])
            c.execute(slots.update().where(slots.c.job == job).values(job=None, expires=None))
        if not self.stopping.is_set():
            self.dispatch()

    def run(self, key, job, task):
        process, release = None, None
        values = {"status": "failed", "error": "FLoemML işçisi başlatılamadı veya bellek sınırına ulaştı."}
        try:
            command = [sys.executable, "--floemml-worker"] if getattr(sys, "frozen", False) else [
                sys.executable, "-m", "floem_bi.forecast_worker"]
            env = {k:v for k,v in os.environ.items() if k.upper() in {
                "SYSTEMROOT","WINDIR","PATH","TEMP","TMP","TMPDIR","LANG","LC_ALL","PYTHONPATH","SYSTEMDRIVE"}}
            env.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
            timeout = self.seconds or TIMEOUT
            task = {**task, "timeout": timeout, "memory_mb": self.memory_mb, "max_series": self.max_series}
            deadline = time.monotonic() + timeout
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                env=env, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            release = windows_job(process) if self.memory_mb == 2048 else windows_job(process, self.memory_mb * 1024**2)
            process.stdin.write(json.dumps(task).encode() + b"\n")
            process.stdin.close()
            process.stdin = None
            while True:
                with self.engine.connect() as c:
                    active = c.scalar(select(experiments.c.job).where(experiments.c.id == key))
                if active != job or self.stopping.is_set():
                    values = {"status":"cancelled", "error":"İş iptal edildi."}
                    break
                if time.monotonic() >= deadline:
                    values["error"] = "FLoemML işinin süre sınırı aşıldı."
                    break
                try:
                    data, _ = process.communicate(timeout=.25)
                except subprocess.TimeoutExpired:
                    continue
                if process.returncode:
                    break
                answer = json.loads(data)
                if "error" in answer:
                    values["error"] = answer["error"]
                else:
                    field, status = ("preview", "ready") if task["preview"] else ("result", "completed")
                    result = answer["ok"]
                    if not task["preview"] and result.get("reason"):
                        status = "failed"
                    values = {"status":status, field:json.dumps(result, allow_nan=False), "error": result.get("reason", "") if status == "failed" else ""}
                break
        except (OSError, ValueError, RuntimeError):
            pass
        finally:
            if process:
                if process.poll() is None:
                    process.kill()
                    process.communicate()
                elif process.stdout:
                    process.stdout.close()
            if release:
                release()
            self.finish(key, job, values)
