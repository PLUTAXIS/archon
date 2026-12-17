from __future__ import annotations

import builtins
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from archon.ingest import watcher


def test_wait_for_file_transfer_requires_multiple_stable_checks(tmp_path: Path) -> None:
    target = tmp_path / "sample.xlsx"
    target.write_bytes(b"abc")
    assert watcher.wait_for_file_transfer(
        str(target), timeout=2.0, stable_checks=3, poll_interval=0.01
    )

    empty = tmp_path / "empty.xlsx"
    empty.write_bytes(b"")
    assert not watcher.wait_for_file_transfer(
        str(empty), timeout=0.05, stable_checks=3, poll_interval=0.01
    )


def test_claim_file_is_atomic_under_concurrency(tmp_path: Path) -> None:
    target = tmp_path / "race.xlsx"
    target.write_bytes(b"payload")

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda i: watcher.claim_file(str(target), f"run{i}"), range(8)))

    claimed = [r for r in results if r is not None]
    assert len(claimed) == 1
    assert Path(claimed[0]).exists()
    assert not target.exists()


def test_process_file_retries_on_transfer_timeout(tmp_path: Path) -> None:
    target = tmp_path / "slow.xlsx"
    target.write_bytes(b"data")

    calls = {"n": 0}

    def fake_wait(*args, **kwargs) -> bool:
        calls["n"] += 1
        return False

    with patch.object(watcher, "wait_for_file_transfer", side_effect=fake_wait):
        ok = watcher.process_file(
            str(target),
            transfer_timeout=0.01,
            max_transfer_attempts=3,
            retry_delay=0.0,
        )

    assert not ok
    assert calls["n"] == 3


def test_process_file_survives_ledger_oserror(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    drop = tmp_path / "Dropzone"
    drop.mkdir()
    target = drop / "locked.xlsx"
    target.write_bytes(b"not-a-zip")

    real_open = builtins.open

    def guarded_open(file, mode="r", *args, **kwargs):
        if "w" in mode and str(file).startswith("exceptions_ledger_"):
            raise OSError("disk full")
        return real_open(file, mode, *args, **kwargs)

    with (
        patch.object(watcher, "is_password_protected", return_value=True),
        patch.object(builtins, "open", side_effect=guarded_open),
    ):
        # Must not raise OSError into the watchdog dispatcher thread
        watcher.process_file(
            str(target),
            transfer_timeout=1.0,
            max_transfer_attempts=1,
            retry_delay=0.0,
            stable_checks=2,
            poll_interval=0.01,
        )
