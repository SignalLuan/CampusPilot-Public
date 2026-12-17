"""Offline OCR boundaries; all images and child commands here are synthetic."""
import json
import os
from pathlib import Path
import struct
import sys
import zlib

import pytest


def module():
    from app.importing import image_text
    return image_text


def test_rejects_empty_oversized_and_active_image_types_before_runner(monkeypatch):
    ocr = module()
    reader = ocr.ImageTextReader()
    monkeypatch.setattr(reader, "_invoke", lambda *_: pytest.fail("invalid input reached runner"))
    assert reader.read(b"", "image/png").status == "failed"
    assert reader.read(b"x" * (ocr.MAX_IMAGE_BYTES + 1), "image/png").status == "failed"
    assert reader.read(b"<svg><script/></svg>", "image/svg+xml").status == "unavailable"
    assert reader.read(b"<html/>", "text/html").status == "unavailable"


def test_chinese_text_and_no_text_are_distinct(monkeypatch):
    ocr = module()
    reader = ocr.ImageTextReader()
    monkeypatch.setattr(reader, "_invoke", lambda *_: {"status": "text", "text": "  报名截止：12月3日\n材料要求  "})
    assert reader.read(b"synthetic image", "image/png; charset=binary") == ocr.ImageText("报名截止：12月3日\n材料要求", "text", None)
    monkeypatch.setattr(reader, "_invoke", lambda *_: {"status": "no_text", "text": ""})
    assert reader.read(b"synthetic image", "image/png").status == "no_text"


@pytest.mark.parametrize("payload", [None, [], {"status": "other"}, {"status": "text", "text": 10},
                                     {"status": "no_text", "text": "实际有文字"},
                                     {"status": "text", "text": ""},
                                     {"status": "text", "text": "x" * 200_001}])
def test_rejects_invalid_or_unbounded_runner_results(monkeypatch, payload):
    reader = module().ImageTextReader()
    monkeypatch.setattr(reader, "_invoke", lambda *_: payload)
    assert reader.read(b"synthetic", "image/png").status == "failed"


def test_unavailable_is_not_silently_classified_as_decoration(monkeypatch):
    reader = module().ImageTextReader()
    monkeypatch.setattr(reader, "_invoke", lambda *_: {"status": "unavailable", "text": "", "reason": "chinese_ocr_unavailable"})
    result = reader.read(b"synthetic", "image/png")
    assert result.status == "unavailable"
    assert result.reason == "chinese_ocr_unavailable"


def test_fixed_runner_arguments_isolated_environment_and_cleanup(monkeypatch, tmp_path):
    ocr = module()
    monkeypatch.setenv("SYNTHETIC_PRIVATE_KEY", "not-for-child")
    monkeypatch.setattr(ocr, "_powershell", lambda: Path(sys.executable))
    observed = {}
    def run(command, *, directory, env, timeout):
        observed["directory"] = directory
        assert command[1:7] == ["-NoProfile", "-NonInteractive", "-Mta", "-ExecutionPolicy", "Bypass", "-File"]
        assert Path(command[7]).name == "image_text_runner.ps1"
        assert "SYNTHETIC_PRIVATE_KEY" not in env
        assert Path(command[-1]).read_bytes() == b"<script>never executed</script>"
        return json.dumps({"status": "text", "text": "合成文字"}).encode()
    monkeypatch.setattr(ocr, "_bounded_run", run)
    result = ocr.ImageTextReader().read(b"<script>never executed</script>", "image/png")
    assert result.text == "合成文字"
    assert not Path(observed["directory"]).exists()


def test_controlled_child_output_limit_and_timeout(tmp_path):
    ocr = module()
    with pytest.raises(ocr.OcrRunError, match="output_limit"):
        ocr._bounded_run([sys.executable, "-c", "import sys;sys.stdout.write('x'*1000000)"], directory=str(tmp_path), env={}, timeout=3)
    with pytest.raises(ocr.OcrRunError, match="timeout"):
        ocr._bounded_run([sys.executable, "-c", "import time;time.sleep(30)"], directory=str(tmp_path), env={}, timeout=0.1)


def test_controlled_child_exit_and_missing_binary(tmp_path):
    ocr = module()
    with pytest.raises(ocr.OcrRunError, match="exit_code"):
        ocr._bounded_run([sys.executable, "-c", "raise SystemExit(7)"], directory=str(tmp_path), env={}, timeout=3)
    with pytest.raises(ocr.OcrRunError, match="unavailable"):
        ocr._bounded_run([str(tmp_path / "missing-ocr-binary")], directory=str(tmp_path), env={}, timeout=3)
    raw = ocr._bounded_run([sys.executable, "-c", "print('bounded')"], directory=str(tmp_path), env={}, timeout=3)
    assert raw.strip() == b"bounded"


@pytest.mark.parametrize("failure", ["timeout", "output_limit", "exit_code", "bad_json"])
def test_runner_errors_have_bounded_safe_reasons(monkeypatch, failure):
    ocr = module()
    reader = ocr.ImageTextReader()
    def invoke(*_):
        raise ocr.OcrRunError(failure)
    monkeypatch.setattr(reader, "_invoke", invoke)
    result = reader.read(b"synthetic", "image/png")
    assert result.status == "failed"
    assert result.reason == "ocr_" + failure


def png(width, height):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    compressor = zlib.compressobj()
    compressed = bytearray()
    row = b"\x00" * (width * 3 + 1)
    for _ in range(height):
        compressed.extend(compressor.compress(row))
    compressed.extend(compressor.flush())
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", bytes(compressed)) + chunk(b"IEND", b""))


def require_system_chinese_ocr():
    """Check an optional OS prerequisite separately from per-image behavior.

    A hosted runner can spend >30s starting its first Windows PowerShell.
    Only a real unavailable result permits skipping; timeout is still a failure.
    """
    ocr = module()
    with pytest.MonkeyPatch.context() as probe:
        probe.setattr(ocr, 'OCR_TIMEOUT', 60)
        result = ocr.ImageTextReader().read(png(64, 64), 'image/png')
    if result.status == 'unavailable' and result.reason in {'chinese_ocr_unavailable', 'windows_ocr_unavailable'}:
        pytest.skip('Chinese system OCR prerequisite: ' + result.reason)
    if result.status not in {'text', 'no_text'}:
        pytest.fail('System OCR capability probe failed: ' + str(result.reason))


@pytest.fixture(scope='module')
def system_chinese_ocr():
    require_system_chinese_ocr()


@pytest.mark.parametrize('status,reason', [('failed', 'ocr_timeout'), ('unavailable', 'ocr_busy')])
def test_capability_probe_does_not_turn_unknown_failures_into_skips(monkeypatch, status, reason):
    ocr = module()
    original_timeout = ocr.OCR_TIMEOUT
    monkeypatch.setattr(ocr.ImageTextReader, 'read', lambda *_: ocr.ImageText('', status, reason))
    with pytest.raises(pytest.fail.Exception, match='capability probe failed'):
        require_system_chinese_ocr()
    assert ocr.OCR_TIMEOUT == original_timeout


def test_capability_probe_skips_only_a_real_missing_recognizer(monkeypatch):
    ocr = module()
    original_timeout = ocr.OCR_TIMEOUT
    monkeypatch.setattr(ocr.ImageTextReader, 'read', lambda *_: ocr.ImageText('', 'unavailable', 'chinese_ocr_unavailable'))
    with pytest.raises(pytest.skip.Exception, match='chinese_ocr_unavailable'):
        require_system_chinese_ocr()
    assert ocr.OCR_TIMEOUT == original_timeout


@pytest.mark.parametrize('reason', ['ocr_busy', 'ocr_unavailable'])
def test_supported_host_per_image_errors_are_failures_not_skips(monkeypatch, reason):
    ocr = module()
    monkeypatch.setattr(ocr.ImageTextReader, 'read', lambda *_: ocr.ImageText('', 'unavailable', reason))
    cases = [lambda: test_real_runner_rejects_dimensions_and_pixel_bombs(10001, 1, None),
             lambda: test_real_runner_blank_image_and_invalid_bytes(None)]
    for case in cases:
        try:
            with pytest.raises(AssertionError):
                case()
        except pytest.skip.Exception:
            pytest.fail('An error on a supported OCR host was incorrectly skipped')


@pytest.mark.skipif(os.name != "nt", reason="Windows OCR integration")
@pytest.mark.parametrize("width,height", [(10001, 1), (6000, 5000)])
def test_real_runner_rejects_dimensions_and_pixel_bombs(width, height, system_chinese_ocr):
    result = module().ImageTextReader().read(png(width, height), "image/png")
    assert result.status == "failed"
    assert result.reason == "image_pixel_limit"


@pytest.mark.skipif(os.name != "nt", reason="Windows OCR integration")
def test_real_runner_blank_image_and_invalid_bytes(system_chinese_ocr):
    reader = module().ImageTextReader()
    blank = reader.read(png(64, 64), "image/png")
    assert blank.status == "no_text"
    invalid = reader.read(b"invalid raster bytes", "image/png")
    assert invalid.status == "failed"
    assert invalid.reason == "image_decode_or_ocr_failed"
