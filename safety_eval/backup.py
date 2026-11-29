"""Database backups: a consistent copy of the SQLite file, kept in <data dir>/backups.

The app makes one automatically every [product] backup_every_hours. Run `python -m safety_eval.backup` for one now.
"""
from __future__ import annotations

import sqlite3
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path


def backup_dir(db_path: Path) -> Path:
    return Path(db_path).parent / "backups"


def make_backup(db_path: Path, keep: int = 14) -> Path:
    folder = backup_dir(db_path)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{Path(db_path).stem}-{datetime.now(timezone.utc):%Y%m%d-%H%M%S-%f}.db"
    src = sqlite3.connect(db_path, timeout=30)
    dst = sqlite3.connect(target)
    try:
        with dst:
            src.backup(dst)
    finally:
        dst.close()
        src.close()
    for old in list_backups(db_path)[keep:]:
        old.unlink(missing_ok=True)
    return target


def list_backups(db_path: Path) -> list[Path]:
    folder = backup_dir(db_path)
    return sorted(folder.glob("*.db"), reverse=True) if folder.exists() else []


def latest_age_hours(db_path: Path) -> float | None:
    found = list_backups(db_path)
    if not found:
        return None
    return (time.time() - found[0].stat().st_mtime) / 3600


class BackupScheduler:
    """Background thread that backs the database up when the newest copy is older than the interval."""

    def __init__(self, db_path: Path, every_hours: float, keep: int):
        self.db_path, self.every_hours, self.keep = Path(db_path), every_hours, keep
        self.last_error: str | None = None
        if every_hours > 0:
            threading.Thread(target=self._loop, name="backups", daemon=True).start()

    def _loop(self) -> None:
        while True:
            try:
                age = latest_age_hours(self.db_path)
                if self.db_path.exists() and (age is None or age >= self.every_hours):
                    make_backup(self.db_path, self.keep)
                self.last_error = None
            except (OSError, sqlite3.Error) as e:
                self.last_error = str(e)
            time.sleep(600)


def main() -> int:
    from .config import load_config
    cfg = load_config()
    path = make_backup(cfg.path("database"), int(cfg.product.get("backup_keep", 14)))
    sys.stdout.write(f"Backup written to {path}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
