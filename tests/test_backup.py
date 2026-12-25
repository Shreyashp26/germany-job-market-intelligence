import gzip

from jobmarket import backup


def make_raw(tmp_path, days):
    for day, text in days.items():
        folder = tmp_path / "raw" / "arbeitnow" / f"dt={day}"
        folder.mkdir(parents=True)
        (folder / "jobs.jsonl").write_text(text, encoding="utf-8")
    return tmp_path / "raw"


def test_backup_copies_every_day_compressed(tmp_path):
    raw = make_raw(tmp_path, {"2026-12-22": '{"a": 1}\n', "2026-12-23": '{"b": 2}\n'})
    assert backup.backup_raw(raw, tmp_path / "bk") == {"written": 2, "unchanged": 0, "total": 2}
    packed = tmp_path / "bk" / "arbeitnow" / "dt=2026-12-22" / "jobs.jsonl.gz"
    assert gzip.decompress(packed.read_bytes()).decode() == '{"a": 1}\n'


def test_backup_is_idempotent_and_picks_up_changes(tmp_path):
    raw = make_raw(tmp_path, {"2026-12-22": "one\n"})
    backup.backup_raw(raw, tmp_path / "bk")
    assert backup.backup_raw(raw, tmp_path / "bk") == {"written": 0, "unchanged": 1, "total": 1}
    (raw / "arbeitnow" / "dt=2026-12-22" / "jobs.jsonl").write_text("two\n")
    assert backup.backup_raw(raw, tmp_path / "bk")["written"] == 1
    assert not list((tmp_path / "bk").rglob("*.tmp"))


def test_restore_brings_back_deleted_days_but_never_overwrites(tmp_path):
    raw = make_raw(tmp_path, {"2026-12-22": "old\n", "2026-12-23": "new\n"})
    backup.backup_raw(raw, tmp_path / "bk")
    (raw / "arbeitnow" / "dt=2026-12-22" / "jobs.jsonl").unlink()
    (raw / "arbeitnow" / "dt=2026-12-23" / "jobs.jsonl").write_text("edited since\n")
    assert backup.restore_raw(tmp_path / "bk", raw) == {"restored": 1, "skipped": 1}
    assert (raw / "arbeitnow" / "dt=2026-12-22" / "jobs.jsonl").read_text() == "old\n"
    assert (raw / "arbeitnow" / "dt=2026-12-23" / "jobs.jsonl").read_text() == "edited since\n"


def test_backup_of_an_empty_raw_folder_is_fine(tmp_path):
    assert backup.backup_raw(tmp_path / "nothing", tmp_path / "bk")["total"] == 0


def test_default_folder_can_be_set_with_an_environment_variable(monkeypatch, tmp_path):
    monkeypatch.setenv("JOBMARKET_BACKUP_DIR", str(tmp_path / "elsewhere"))
    assert backup.default_backup_dir() == tmp_path / "elsewhere"
