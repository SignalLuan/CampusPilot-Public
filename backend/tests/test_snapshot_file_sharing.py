"""Publish the same synthetic snapshot after real Windows readers release it."""
import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path

import pytest

import app.collection.worker as worker
from app.collection.worker import Collector, input_slug


@pytest.fixture
def snapshot(tmp_path):
    def forbidden(*args, **kwargs):
        pytest.fail("snapshot publication must not fetch or extract")

    collector = Collector(object(), tmp_path, sources=(), fetcher=forbidden, extractor=forbidden)
    prepared = {"html": "<p>synthetic snapshot</p>", "text": "synthetic snapshot",
                "metadata": {"synthetic": True}}
    job = {"id": "a" * 32, "fingerprint": hashlib.sha256(prepared["text"].encode()).hexdigest()}
    target = tmp_path / "data/samples" / input_slug(job)
    return collector, job, prepared, target


@pytest.fixture
def windows_handles():
    if os.name != "nt":
        pytest.skip("requires Windows directory rename semantics")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                  wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handles = []

    def hold(stage, kind):
        path = stage / "source.html" if kind == "child" else stage
        flags = 0 if kind == "child" else 0x02000000  # FILE_FLAG_BACKUP_SEMANTICS
        handle = kernel.CreateFileW(str(path), 0x80000000, 3, None, 3, flags, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        handles.append(handle)
        return handle

    def close(handle):
        assert kernel.CloseHandle(handle)
        handles.remove(handle)

    yield hold, close
    for handle in handles:
        kernel.CloseHandle(handle)


@pytest.mark.parametrize("kind, expected_error", [("child", 5), ("directory", 32)])
def test_snapshot_publishes_same_staged_bytes_after_windows_reader_closes(
        snapshot, windows_handles, monkeypatch, kind, expected_error):
    """A brief child-file/directory reader must not discard a complete snapshot."""
    collector, job, prepared, target = snapshot
    hold, close = windows_handles
    rename = Path.rename
    stages, errors, handles = [], [], []

    def publish(stage, destination):
        stages.append(stage)
        if len(stages) == 1:
            handles.append(hold(stage, kind))
        try:
            return rename(stage, destination)
        except PermissionError as exc:
            errors.append(exc.winerror)
            raise

    def release_reader(delay):
        assert 0 < delay <= 0.5
        assert not target.exists()
        assert (stages[0] / "source.html").read_text(encoding="utf-8") == "<p>synthetic snapshot</p>"
        assert (stages[0] / "source.txt").read_text(encoding="utf-8") == "synthetic snapshot"
        close(handles.pop())

    monkeypatch.setattr(Path, "rename", publish)
    monkeypatch.setattr(worker.time, "sleep", release_reader)
    collector.snapshot(job, prepared)

    assert errors == [expected_error]
    assert len(stages) == 2 and stages[0] == stages[1]
    assert (target / "source.html").read_text(encoding="utf-8") == "<p>synthetic snapshot</p>"
    assert (target / "source.txt").read_text(encoding="utf-8") == "synthetic snapshot"
    assert not stages[0].exists()


@pytest.mark.parametrize("kind, expected_error", [("child", 5), ("directory", 32)])
def test_persistent_windows_reader_leaves_staged_snapshot_and_raises_within_bound(
        snapshot, windows_handles, monkeypatch, kind, expected_error, caplog):
    collector, job, prepared, target = snapshot
    hold, close = windows_handles
    rename = Path.rename
    stages, handles, delays = [], [], []

    def publish(stage, destination):
        stages.append(stage)
        if not handles:
            handles.append(hold(stage, kind))
        return rename(stage, destination)

    monkeypatch.setattr(Path, "rename", publish)
    monkeypatch.setattr(worker.time, "sleep", delays.append)
    try:
        with pytest.raises(PermissionError) as caught:
            collector.snapshot(job, prepared)
        assert caught.value.winerror == expected_error
        assert 1 <= len(delays) <= 6 and sum(delays) <= 0.5
        assert len(set(stages)) == 1
        assert not target.exists()
        assert (stages[0] / "source.txt").read_text(encoding="utf-8") == "synthetic snapshot"
        assert "Snapshot publication failed" in caplog.text
        assert str(collector.root) not in caplog.text
    finally:
        close(handles.pop())


def test_destination_collision_is_raised_without_retry_or_overwriting_existing_data(snapshot, monkeypatch):
    collector, job, prepared, target = snapshot
    rename = Path.rename

    def collide(stage, destination):
        target.mkdir()
        (target / "existing.txt").write_text("preserve existing snapshot", encoding="utf-8")
        return rename(stage, destination)

    def unexpected_retry(delay):
        pytest.fail("destination collision must not be retried")

    monkeypatch.setattr(Path, "rename", collide)
    monkeypatch.setattr(worker.time, "sleep", unexpected_retry)
    with pytest.raises(FileExistsError if os.name == "nt" else OSError):
        collector.snapshot(job, prepared)
    assert (target / "existing.txt").read_text(encoding="utf-8") == "preserve existing snapshot"
    assert not (target / "source.txt").exists()


@pytest.mark.parametrize("failure", [PermissionError("permanent permission failure"), OSError("disk failure")])
def test_unrelated_snapshot_rename_errors_are_raised_without_retry(snapshot, monkeypatch, failure):
    collector, job, prepared, target = snapshot

    def fail(stage, destination):
        raise failure

    def unexpected_retry(delay):
        pytest.fail("unrelated rename errors must not be retried")

    monkeypatch.setattr(Path, "rename", fail)
    monkeypatch.setattr(worker.time, "sleep", unexpected_retry)
    with pytest.raises(type(failure)) as caught:
        collector.snapshot(job, prepared)
    assert caught.value is failure
    assert not target.exists()
