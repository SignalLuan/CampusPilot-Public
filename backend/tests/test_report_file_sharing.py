"""Real Windows handles reproduce report publication failures; no network/model use."""
import ctypes
from ctypes import wintypes
import os
import stat

import pytest

import app.importing.service as importing
from app.importing.service import ImportService


@pytest.fixture
def saved_report(tmp_path):
    service = ImportService(tmp_path / "imports", activity_generator=object())
    report = service.create("https://www.sysu.edu.cn/notice", queued=True)
    path = service.root / (report.id + ".json")
    before = path.read_bytes()
    report.status = "finished"
    report.body.text = "replacement body"
    return service, report, path, before


@pytest.fixture
def windows_handles():
    if os.name != "nt":
        pytest.skip("requires Windows file sharing semantics")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                  wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handles = []

    def hold(path):
        # Permit reads and writes but deny delete sharing, including rename/replace.
        handle = kernel.CreateFileW(str(path), 0x80000000, 3, None, 3, 0, None)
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


@pytest.mark.parametrize("held, expected_winerror", [("source", 32), ("destination", 5)])
def test_report_publish_recovers_after_real_windows_reader_closes(
        saved_report, windows_handles, monkeypatch, held, expected_winerror):
    """Without bounded replacement retry, a brief file reader aborts a finished report."""
    service, report, path, before = saved_report
    hold, close = windows_handles
    replace = os.replace
    handle = None
    failures, sources = [], []

    def publish(source, destination):
        nonlocal handle
        sources.append(source)
        if len(sources) == 1:
            handle = hold(source if held == "source" else destination)
        try:
            replace(source, destination)
        except PermissionError as exc:
            failures.append(exc.winerror)
            raise

    def release_reader(delay):
        nonlocal handle
        assert 0 < delay <= 0.5
        assert path.read_bytes() == before
        assert service.get(report.id).status == "queued"
        close(handle)
        handle = None

    monkeypatch.setattr(importing.os, "replace", publish)
    monkeypatch.setattr(importing.time, "sleep", release_reader)
    service._save(report)

    assert failures == [expected_winerror]
    assert len(sources) == 2 and sources[0] == sources[1]
    assert service.get(report.id).status == "finished"
    restored = ImportService(service.root, activity_generator=object()).get(report.id)
    assert restored.status == "finished" and restored.body.text == "replacement body"
    assert not list(service.root.glob("*.tmp"))


@pytest.mark.parametrize("held, expected_winerror", [("source", 32), ("destination", 5)])
def test_persistent_windows_reader_preserves_old_report_and_raises_within_bound(
        saved_report, windows_handles, monkeypatch, held, expected_winerror):
    service, report, path, before = saved_report
    hold, close = windows_handles
    handle = None
    replace = os.replace
    delays = []

    def publish(source, destination):
        nonlocal handle
        if handle is None:
            handle = hold(source if held == "source" else destination)
        replace(source, destination)

    monkeypatch.setattr(importing.os, "replace", publish)
    monkeypatch.setattr(importing.time, "sleep", delays.append)
    try:
        with pytest.raises(PermissionError) as caught:
            service._save(report)
        assert caught.value.winerror == expected_winerror
        # Cleanup must not replace the publication failure with an unlink failure.
        assert caught.value.filename2 == str(path)
        assert 1 <= len(delays) <= 6 and sum(delays) <= 0.5
        assert path.read_bytes() == before
        assert service.get(report.id).status == "queued"
        assert service._sizes[report.id] == len(before)
        if held == "destination":
            assert not list(service.root.glob("*.tmp"))
    finally:
        close(handle)
        for temp in service.root.glob("*.tmp"):
            temp.unlink()


@pytest.mark.skipif(os.name != "nt", reason="Windows read-only replacement error")
def test_readonly_report_remains_readonly_and_save_failure_is_not_hidden(saved_report, monkeypatch):
    service, report, path, before = saved_report
    delays = []
    monkeypatch.setattr(importing.time, "sleep", delays.append)
    path.chmod(stat.S_IREAD)
    try:
        with pytest.raises(PermissionError) as caught:
            service._save(report)
        assert caught.value.winerror == 5
        assert len(delays) <= 6 and sum(delays) <= 0.5
        assert path.read_bytes() == before
        assert not path.stat().st_mode & stat.S_IWRITE
        assert service.get(report.id).status == "queued"
        assert not list(service.root.glob("*.tmp"))
    finally:
        path.chmod(stat.S_IWRITE)


@pytest.mark.parametrize("failure", [PermissionError("permanent permission failure"),
                                     OSError("disk failure")])
def test_unrelated_filesystem_errors_are_raised_without_retry(saved_report, monkeypatch, failure):
    service, report, path, before = saved_report

    def fail(source, destination):
        raise failure

    def unexpected_retry(delay):
        pytest.fail("unrelated filesystem errors must not be retried")

    monkeypatch.setattr(importing.os, "replace", fail)
    monkeypatch.setattr(importing.time, "sleep", unexpected_retry)
    with pytest.raises(type(failure)) as caught:
        service._save(report)
    assert caught.value is failure
    assert path.read_bytes() == before
    assert service.get(report.id).status == "queued"
    assert not list(service.root.glob("*.tmp"))
