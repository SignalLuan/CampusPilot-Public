"""Read only registered, reviewed public files. No network or environment loading."""

from __future__ import annotations

import ipaddress
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from jsonschema import Draft7Validator, FormatChecker
from jsonschema.exceptions import SchemaError, ValidationError as SchemaValidationError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.schemas import Extraction, NoticeDetails, PublicSource


NOTICE_DETAILS_MAX_BYTES = 1024 * 1024


class PublicDataError(Exception):
    """A deliberately path-free failure at the public-data boundary."""


class CatalogEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$")
    directory: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$")
    annotation_file: Literal["annotation.v2.json"]
    annotation_status: Literal["reference_reviewed"]
    model_tested: bool


class Catalog(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Literal[1]
    data_mode: Literal["reviewed_public_samples"]
    samples: list[CatalogEntry]


@dataclass(frozen=True)
class PublicRecord:
    id: str
    extraction: Extraction
    source: PublicSource
    model_tested: bool
    notice_details: NoticeDetails | None = None


def _safe_path(path: Path, *, directory: bool = False) -> Path:
    # is_junction covers Windows reparse-point directories as well as symlinks.
    if path.is_symlink() or path.is_junction():
        raise PublicDataError
    if not (path.is_dir() if directory else path.is_file()):
        raise PublicDataError
    return path


def _reject_non_json_constant(value: str):
    raise ValueError("Non-JSON numeric constant")


def _read_json(path: Path, *, max_bytes: int | None = None):
    path = _safe_path(path)
    if max_bytes is not None and path.stat().st_size > max_bytes:
        raise PublicDataError
    raw = path.read_text(encoding="utf-8-sig")
    if max_bytes is not None and len(raw.encode("utf-8")) > max_bytes:
        raise PublicDataError
    return json.loads(raw, parse_constant=_reject_non_json_constant)


def _public_url(value: object) -> str:
    if not isinstance(value, str) or "\\" in value or any(c.isspace() or ord(c) < 32 for c in value):
        raise PublicDataError
    parsed = urlsplit(value)
    if parsed.scheme not in {"https", "http"} or not parsed.hostname:
        raise PublicDataError
    if parsed.username is not None or parsed.password is not None:
        raise PublicDataError
    hostname = parsed.hostname.lower().rstrip(".")
    # Validate the port without fetching or resolving the public address.
    if parsed.port is not None and not 1 <= parsed.port <= 65535:
        raise PublicDataError
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        hostname = hostname.encode("idna").decode("ascii")
        if "." not in hostname or hostname.endswith((".localhost", ".local", ".internal", ".test", ".invalid")):
            raise PublicDataError
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", hostname):
            raise PublicDataError
        if not re.search(r"[a-z]", hostname.rsplit(".", 1)[-1]):
            raise PublicDataError
    else:
        if not address.is_global:
            raise PublicDataError
    return value


def _notice_details(directory: Path, source_text: str) -> NoticeDetails | None:
    path = directory / "notice_details.json"
    # Check reparse points before exists(): dangling links are unsafe, not absent.
    if path.is_symlink() or path.is_junction():
        raise PublicDataError
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    details = NoticeDetails.model_validate(_read_json(path, max_bytes=NOTICE_DETAILS_MAX_BYTES))
    for section in details.sections:
        for item in section.items:
            # Exact substrings preserve paragraph boundaries and do not combine
            # unrelated passages into seemingly continuous supporting evidence.
            if any(evidence.excerpt not in source_text for evidence in item.evidence):
                raise PublicDataError
            if any(fact.value not in source_text for fact in item.facts):
                raise PublicDataError
            for link in item.links:
                if _public_url(link.url) not in source_text:
                    raise PublicDataError
    return details


class PublicFileSource:
    def __init__(self, *, catalog_path: Path, data_root: Path, schema_path: Path):
        self.catalog_path = Path(catalog_path).absolute()
        self.data_root = Path(data_root).absolute()
        self.schema_path = Path(schema_path).absolute()

    def load(self) -> tuple[PublicRecord, ...]:
        try:
            return self._load_reviewed_records()
        except (OSError, ValueError, TypeError, RecursionError, ValidationError,
                SchemaError, SchemaValidationError, PublicDataError):
            raise PublicDataError("Reviewed public data unavailable") from None

    def _load_reviewed_records(self) -> tuple[PublicRecord, ...]:
        _safe_path(self.data_root, directory=True)
        samples_root = _safe_path(self.data_root / "samples", directory=True)
        if self.catalog_path != self.data_root / "public_catalog.json":
            raise PublicDataError
        catalog = Catalog.model_validate(_read_json(self.catalog_path))
        if len({entry.id for entry in catalog.samples}) != len(catalog.samples):
            raise PublicDataError
        schema = _read_json(self.schema_path)
        Draft7Validator.check_schema(schema)
        validator = Draft7Validator(schema, format_checker=FormatChecker())
        records = []
        for entry in catalog.samples:
            # The registry is validated before any sample path is built. Client IDs
            # never reach this code and the loader never enumerates directories.
            directory = _safe_path(samples_root / entry.directory, directory=True)
            if directory.resolve().parent != samples_root.resolve():
                raise PublicDataError
            extraction_data = _read_json(directory / entry.annotation_file)
            validator.validate(extraction_data)
            extraction = Extraction.model_validate(extraction_data)
            metadata = _read_json(directory / "source_metadata.json")
            if not isinstance(metadata, dict) or metadata.get("http_status") != 200:
                raise PublicDataError
            if metadata.get("annotation_status") not in {
                "reference_reviewed", "manual_reference_checked_against_saved_html_text",
            }:
                raise PublicDataError
            url = _public_url(metadata.get("source_url"))
            published_date = metadata.get("published_date", extraction.published_date)
            if published_date is not None:
                date.fromisoformat(published_date)
            text = _safe_path(directory / "source.txt").read_text(encoding="utf-8-sig")
            if not text.strip():
                raise PublicDataError
            records.append(PublicRecord(
                id=entry.id, extraction=extraction, model_tested=entry.model_tested,
                source=PublicSource(url=url, published_date=published_date, text=text),
                notice_details=_notice_details(directory, text),
            ))
        return tuple(records)
