"""Keep a compressed copy of the raw postings somewhere safe.

    python -m jobmarket.backup                       # copy data/raw to the backup folder
    python -m jobmarket.backup --to ~/Dropbox/jobs   # or to a folder that your cloud drive syncs
    python -m jobmarket.backup --restore             # copy the backup back into data/raw

Why: Arbeitnow only keeps about a week of postings. Once a posting leaves the feed, your saved file is the only
copy, and the daily files are the history that real trend analysis needs. The default folder (data/backup)
protects you against deleting data/raw by accident, but it is on the same disk. For real protection set
JOBMARKET_BACKUP_DIR (or --to) to a folder on another disk or a synced cloud folder.

The backup is idempotent: unchanged days are not rewritten. Posting text belongs to its publishers, so keep
the backup private. The folder is git-ignored and is never committed.
"""
from __future__ import annotations

import argparse
import gzip
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def default_backup_dir() -> Path:
    return Path(os.environ.get("JOBMARKET_BACKUP_DIR") or ROOT / "data" / "backup").expanduser()


def _compressed(data: bytes) -> bytes:
    return gzip.compress(data, mtime=0)  # fixed timestamp: the same input always gives the same bytes


def backup_raw(raw_dir: Path, backup_dir: Path) -> dict[str, int]:
    """Copy every raw/<source>/dt=*/jobs.jsonl to backup_dir/<same path>.gz. Returns counts."""
    raw_dir, backup_dir = Path(raw_dir), Path(backup_dir)
    written = unchanged = 0
    for source in sorted(raw_dir.glob("*/dt=*/jobs.jsonl")):
        target = backup_dir / source.relative_to(raw_dir).with_suffix(".jsonl.gz")
        packed = _compressed(source.read_bytes())
        if target.exists() and target.read_bytes() == packed:
            unchanged += 1
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(".tmp")
        temporary.write_bytes(packed)
        temporary.replace(target)  # atomic: a crash never leaves a half-written backup
        written += 1
    return {"written": written, "unchanged": unchanged, "total": written + unchanged}


def restore_raw(backup_dir: Path, raw_dir: Path) -> dict[str, int]:
    """Copy backed-up days back into raw_dir. Days that already exist there are left alone."""
    backup_dir, raw_dir = Path(backup_dir), Path(raw_dir)
    restored = skipped = 0
    for packed in sorted(backup_dir.glob("*/dt=*/jobs.jsonl.gz")):
        target = raw_dir / packed.relative_to(backup_dir).with_suffix("")
        if target.exists():
            skipped += 1
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(gzip.decompress(packed.read_bytes()))
        restored += 1
    return {"restored": restored, "skipped": skipped}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Back up or restore the raw postings.")
    parser.add_argument("--raw", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument("--to", type=Path, default=None, help="backup folder (default: JOBMARKET_BACKUP_DIR or data/backup)")
    parser.add_argument("--restore", action="store_true", help="copy the backup back into the raw folder")
    args = parser.parse_args(argv)
    folder = args.to or default_backup_dir()
    if args.restore:
        print(restore_raw(folder, args.raw))
    else:
        print(backup_raw(args.raw, folder))


if __name__ == "__main__":
    main()
