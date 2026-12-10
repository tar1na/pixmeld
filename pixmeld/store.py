"""One-host job queue. SQLite transactions fence owners and worker attempts."""

import hashlib
import json
import os
import shutil
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from . import config as cfg


class Full(Exception):
    pass


class Conflict(Exception):
    pass


class Store:
    def __init__(self, path: Path):
        self.path = path
        self.files = path / "artifacts"
        self.files.mkdir(parents=True, exist_ok=True)
        self.db = path / "jobs.sqlite"

    @contextmanager
    def connect(self, write=False):
        db = sqlite3.connect(self.db, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
            if write:
                db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def init(self):
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
            CREATE TABLE IF NOT EXISTS jobs (
              id TEXT PRIMARY KEY, owner TEXT NOT NULL, idem TEXT, digest TEXT NOT NULL,
              recipe TEXT NOT NULL, lane TEXT NOT NULL, status TEXT NOT NULL,
              created REAL NOT NULL, expires REAL, attempt INTEGER NOT NULL DEFAULT 0,
              reserved INTEGER NOT NULL, lease REAL, result TEXT, error TEXT, code INTEGER, elapsed REAL,
              UNIQUE(owner,idem));
            CREATE TABLE IF NOT EXISTS totals (lane TEXT, code INTEGER, count INTEGER, seconds REAL, PRIMARY KEY(lane,code));
            CREATE INDEX IF NOT EXISTS waiting ON jobs(lane,status,created);
            CREATE INDEX IF NOT EXISTS expiry ON jobs(expires);
            """)

    def submit(self, owner, idem, recipe, data, background):
        spec = recipe.model_dump_json()
        parts = [data, background or b"", spec.encode()]
        digest = hashlib.sha256(
            b"".join(hashlib.sha256(p).digest() for p in parts)
        ).hexdigest()
        with self.connect(True) as db:
            if idem:
                # Release only the key. The sweeper still owns expired files and
                # their storage reservation, even if this transaction rolls back.
                db.execute(
                    "UPDATE jobs SET idem=NULL WHERE owner=? AND idem=? AND expires<=?",
                    (owner, idem, time.time()),
                )
                prev = db.execute(
                    "SELECT id,digest,recipe,status,error FROM jobs WHERE owner=? AND idem=?",
                    (owner, idem),
                ).fetchone()
                if prev:
                    if prev["digest"] != digest:
                        # Additive schema defaults can change canonical JSON across upgrades.
                        previous_digest = hashlib.sha256(
                            b"".join(
                                hashlib.sha256(p).digest()
                                for p in (
                                    data,
                                    background or b"",
                                    prev["recipe"].encode(),
                                )
                            )
                        ).hexdigest()
                        if (
                            previous_digest != prev["digest"]
                            or recipe.model_validate_json(prev["recipe"]) != recipe
                        ):
                            raise Conflict
                    return dict(prev)
            count = db.execute(
                "SELECT count(*) FROM jobs WHERE lane=? AND status IN ('queued','running')",
                (recipe.lane,),
            ).fetchone()[0]
            if count >= cfg.MAX_QUEUE:
                raise Full
            reserve = len(data) + len(background or b"") + cfg.MAX_OUTPUT
            used = db.execute("SELECT coalesce(sum(reserved),0) FROM jobs").fetchone()[
                0
            ]
            if (
                used + reserve > cfg.integer("STORAGE_MIB", 4096) * 1024**2
                or shutil.disk_usage(self.path).free < reserve + 16 * 1024**2
            ):
                raise Full
            key = uuid.uuid4().hex
            folder = self.files / key
            folder.mkdir()
            try:
                (folder / "source").write_bytes(data)
                if background:
                    (folder / "background").write_bytes(background)
                db.execute(
                    "INSERT INTO jobs(id,owner,idem,digest,recipe,lane,status,created,reserved) VALUES(?,?,?,?,?,?,'queued',?,?)",
                    (key, owner, idem, digest, spec, recipe.lane, time.time(), reserve),
                )
            except BaseException:
                shutil.rmtree(folder, ignore_errors=True)
                raise
            return {"id": key, "status": "queued", "error": None}

    def get(self, key, owner):
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM jobs WHERE id=? AND owner=? AND (expires IS NULL OR expires>?)",
                (key, owner, time.time()),
            ).fetchone()
            return dict(row) if row else None

    def claim(self, lane):
        with self.connect(True) as db:
            now = time.time()
            row = db.execute(
                "SELECT * FROM jobs WHERE lane=? AND status='queued' ORDER BY created LIMIT 1",
                (lane,),
            ).fetchone()
            if not row:
                return None
            attempt = row["attempt"] + 1
            db.execute(
                "UPDATE jobs SET status='running',attempt=?,lease=? WHERE id=?",
                (attempt, now + cfg.TIMEOUT + 5, row["id"]),
            )
            return dict(row) | {"attempt": attempt}

    def finish(self, job, data, error, code, elapsed, fmt=None):
        key = job["id"]
        folder = self.files / key
        with self.connect(True) as db:
            current = db.execute(
                "SELECT attempt,status FROM jobs WHERE id=?", (key,)
            ).fetchone()
            if (
                not current
                or current["status"] != "running"
                or current["attempt"] != job["attempt"]
            ):
                return
            name = None
            if data is not None:
                name = "result." + (
                    fmt or json.loads(job["recipe"])["output"]["format"]
                )
                tmp = folder / "writing"
                tmp.write_bytes(data)
                os.replace(tmp, folder / name)
            db.execute(
                "UPDATE jobs SET status=?,result=?,error=?,code=?,expires=?,lease=NULL,elapsed=?,reserved=reserved-? WHERE id=?",
                (
                    "succeeded" if name else "failed",
                    name,
                    error,
                    code,
                    time.time() + cfg.TTL,
                    elapsed,
                    cfg.MAX_OUTPUT - len(data or b""),
                    key,
                ),
            )

            db.execute(
                "INSERT INTO totals VALUES(?,?,1,?) ON CONFLICT(lane,code) DO UPDATE SET count=count+1,seconds=seconds+excluded.seconds",
                (job["lane"], code, elapsed),
            )

    def totals(self):
        with self.connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM totals")]

    def remove(self, key, owner):
        with self.connect(True) as db:
            if db.execute(
                "DELETE FROM jobs WHERE owner=? AND id=?", (owner, key)
            ).rowcount:
                shutil.rmtree(self.files / key, ignore_errors=True)

    def sweep(self, orphans=False):
        now = time.time()
        with self.connect(True) as db:
            db.execute(
                "UPDATE jobs SET status='queued',lease=NULL WHERE status='running' AND lease<? AND attempt<2",
                (now,),
            )
            db.execute(
                "UPDATE jobs SET status='failed',code=503,error='worker failed to finish',expires=?,lease=NULL WHERE status='running' AND lease<?",
                (now + cfg.TTL, now),
            )
            expired = list(db.execute("SELECT id FROM jobs WHERE expires<=?", (now,)))
            db.execute("DELETE FROM jobs WHERE expires<=?", (now,))
            for row in expired:
                shutil.rmtree(self.files / row["id"], ignore_errors=True)
            if orphans:
                for folder in self.files.iterdir():
                    if (
                        folder.is_dir()
                        and not db.execute(
                            "SELECT 1 FROM jobs WHERE id=?", (folder.name,)
                        ).fetchone()
                    ):
                        shutil.rmtree(folder, ignore_errors=True)

    def stats(self):
        with self.connect() as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT lane,status,count(*) AS count,min(created) AS oldest, sum(elapsed) AS seconds FROM jobs GROUP BY lane,status"
                )
            ]
