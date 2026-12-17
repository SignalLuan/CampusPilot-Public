"""Bounded offline Windows OCR. Image bytes are data, never script or commands."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from typing import Literal


MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_TEXT = 50_000
MAX_OUTPUT = 512 * 1024
# Hosted Windows can need >20s just to discover a missing recognizer language.
# Keep a finite total child budget, including startup and capability detection.
OCR_TIMEOUT = 30
_slots = threading.BoundedSemaphore(2)
_RASTER_TYPES = {"image/png", "image/jpeg", "image/jpg", "image/gif", "image/bmp",
                 "image/x-ms-bmp", "image/tiff", "image/webp"}


@dataclass(frozen=True)
class ImageText:
    text: str
    status: Literal["text", "no_text", "unavailable", "failed"]
    reason: str | None = None


class OcrRunError(Exception):
    pass


def _powershell():
    if os.name != "nt":
        return None
    root = os.environ.get("SystemRoot", r"C:\Windows")
    binary = Path(root) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    return binary if binary.is_absolute() and binary.is_file() else None


def _bounded_run(command, *, directory, env, timeout):
    """Cap pipe memory while the child runs; kill and reap on limits/timeouts."""
    try:
        process = subprocess.Popen(command, cwd=directory, env=env, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        raise OcrRunError("unavailable") from None
    output = bytearray()
    overflow = threading.Event()

    def collect():
        while True:
            chunk = process.stdout.read(min(65536, MAX_OUTPUT + 1 - len(output)))
            if not chunk:
                return
            output.extend(chunk)
            if len(output) > MAX_OUTPUT:
                overflow.set()
                process.kill()
                return

    collector = threading.Thread(target=collect, daemon=True)
    collector.start()
    try:
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)
            raise OcrRunError("timeout") from None
        collector.join(timeout=3)
        if collector.is_alive():
            raise OcrRunError("timeout")
        if overflow.is_set():
            raise OcrRunError("output_limit")
        if process.returncode:
            raise OcrRunError("exit_code")
        return bytes(output)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=3)
        process.stdout.close()


class ImageTextReader:
    """Extract raw text, without inferring image meaning or OCR accuracy.

    ``no_text`` means this recognizer returned no text. It does not establish
    that diagrams, maps or photos contain no useful visual information.
    Failures/unavailable must remain unresolved, never decoration decisions.
    """

    def read(self, content: bytes, content_type: str) -> ImageText:
        if not isinstance(content, bytes) or not content or len(content) > MAX_IMAGE_BYTES:
            return ImageText("", "failed", "image_byte_limit_or_empty")
        if content_type.lower().split(";", 1)[0].strip() not in _RASTER_TYPES:
            return ImageText("", "unavailable", "unsupported_image_type")
        if not _slots.acquire(timeout=1):
            return ImageText("", "unavailable", "ocr_busy")
        try:
            try:
                payload = self._invoke(content)
            except OcrRunError as error:
                code = str(error)
                known = {"unavailable", "timeout", "output_limit", "exit_code", "bad_json"}
                return ImageText("", "unavailable" if code == "unavailable" else "failed",
                                 "ocr_" + (code if code in known else "failed"))
            except OSError:
                return ImageText("", "failed", "ocr_local_io_failed")
            if not isinstance(payload, dict):
                return ImageText("", "failed", "ocr_invalid_result")
            status, text = payload.get("status"), payload.get("text", "")
            if (status not in {"text", "no_text", "unavailable", "failed"}
                    or not isinstance(text, str) or len(text) > MAX_TEXT
                    or (status == "text") != bool(text.strip())):
                return ImageText("", "failed", "ocr_invalid_result")
            reason = payload.get("reason")
            # Runner diagnostics contain only fixed codes, never paths or OS exceptions.
            if reason is not None and (not isinstance(reason, str) or len(reason) > 100
                                       or not all(c.isascii() and (c.isalnum() or c == "_") for c in reason)):
                return ImageText("", "failed", "ocr_invalid_result")
            return ImageText(text.strip(), status, reason)
        finally:
            _slots.release()

    def _invoke(self, content):
        binary = _powershell()
        if binary is None:
            raise OcrRunError("unavailable")
        runner = Path(__file__).with_name("image_text_runner.ps1").resolve()
        with tempfile.TemporaryDirectory(prefix="campuspilot-ocr-") as directory:
            source = Path(directory) / "image.bin"
            source.write_bytes(content)
            allowed = {"SYSTEMROOT", "WINDIR", "COMSPEC"}
            env = {key: value for key, value in os.environ.items() if key.upper() in allowed}
            env.update({"TEMP": directory, "TMP": directory, "USERPROFILE": directory,
                        "HOME": directory, "APPDATA": directory, "LOCALAPPDATA": directory})
            # WinRT async completion must not depend on a blocked STA message loop.
            raw = _bounded_run([str(binary), "-NoProfile", "-NonInteractive", "-Mta", "-ExecutionPolicy", "Bypass",
                                "-File", str(runner), "-InputPath", str(source)],
                               directory=directory, env=env, timeout=OCR_TIMEOUT)
            try:
                return json.loads(raw.decode("utf-8-sig"))
            except (ValueError, UnicodeError):
                raise OcrRunError("bad_json") from None
