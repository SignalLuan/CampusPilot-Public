"""Synthetic public fixtures; never load personal configuration or runtime output."""

from __future__ import annotations

import json
import asyncio
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import httpx


NOW = datetime(2026, 11, 25, 12, tzinfo=ZoneInfo("Asia/Shanghai"))
SCHEMA_PATH = Path(__file__).resolve().parents[2] / "contracts/opportunity-extraction.schema.json"


class ASGIClient:
    """Exercise the real ASGI app using the requested httpx test dependency."""

    def __init__(self, app):
        self.app = app

    def request(self, method, url, **kwargs):
        async def send():
            transport = httpx.ASGITransport(app=self.app, raise_app_exceptions=False)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                return await client.request(method, url, **kwargs)
        return asyncio.run(send())

    def get(self, url, **kwargs):
        return self.request("GET", url, **kwargs)

    def post(self, url, **kwargs):
        return self.request("POST", url, **kwargs)

    def options(self, url, **kwargs):
        return self.request("OPTIONS", url, **kwargs)


def annotation() -> dict:
    return {
        "title": "公开合成学术营通知",
        "publisher": "合成学院",
        "category_label": "学术营",
        "published_date": "2026-11-01",
        "published_at": None,
        "location": None,
        "capacity": {"maximum": None, "guaranteed_places": None, "evidence": []},
        "deadlines": [],
        "event_period": {
            "start_date": "2026-12-15", "end_date": "2026-12-16",
            "start_at": None, "end_at": None, "timezone": None,
            "timezone_basis": "unknown", "evidence": [],
        },
        "admission_announcement": {
            "raw_text": None, "normalized_at": None, "timezone": None,
            "timezone_basis": "unknown", "evidence": [],
        },
        "eligibility": [],
        "required_materials": [],
        "other_listed_materials": [],
        "application": {
            "questionnaire_url": None, "questionnaire_specific_deadline": None,
            "email": None, "application_form_pdf": None, "evidence_bundle_pdf": None,
            "evidence_bundle_max_size_raw": None, "evidence_bundle_max_bytes": None,
            "application_form_filename_template": None,
            "evidence_bundle_filename_template": None, "email_subject_template": None,
            "evidence": [],
        },
        "costs": {"provided": None, "self_paid": None, "application_fee": None, "evidence": []},
        "contact": {"name": None, "phone": None, "email": None, "evidence": []},
        "workload_estimate_hours": None,
        "review_notes": ["合成公开测试数据，非真实机会。"],
    }


def deadline(date=None, timestamp=None, kind="application_registration", raw="测试截止"):
    return {
        "kind": kind, "raw_text": raw, "date": date, "normalized_at": timestamp,
        "timezone": "Asia/Shanghai" if timestamp else None,
        "timezone_basis": "context_inferred" if timestamp else "unknown",
        "applies_to": "申请人", "evidence": [{"excerpt": "合成截止证据"}],
    }


class PublicFixture:
    def __init__(self, root: Path):
        self.root = root
        self.data_root = root / "data"
        self.samples = self.data_root / "samples"
        self.samples.mkdir(parents=True)
        self.catalog_path = self.data_root / "public_catalog.json"
        self.entries = []
        self.write_catalog()

    def write_catalog(self):
        self.write_json(self.catalog_path, {
            "schema_version": 1,
            "data_mode": "reviewed_public_samples",
            "samples": self.entries,
        })

    @staticmethod
    def write_json(path, value):
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    def add(self, sample_id="synthetic_001", extraction=None, **entry_overrides):
        directory = self.samples / sample_id
        directory.mkdir()
        self.write_json(directory / "annotation.v2.json", deepcopy(extraction or annotation()))
        self.write_json(directory / "source_metadata.json", {
            "source_url": "https://example.edu.cn/public/notice",
            "http_status": 200,
            "annotation_status": "reference_reviewed",
        })
        (directory / "source.txt").write_text("已审阅的合成公开通知正文。", encoding="utf-8")
        entry = {
            "id": sample_id, "directory": sample_id,
            "annotation_file": "annotation.v2.json",
            "annotation_status": "reference_reviewed", "model_tested": False,
        }
        entry.update(entry_overrides)
        self.entries.append(entry)
        self.write_catalog()
        return directory

    def client(self, *, clock=lambda: NOW):
        from app.main import create_app

        return ASGIClient(create_app(
            catalog_path=self.catalog_path, data_root=self.data_root,
            schema_path=SCHEMA_PATH, clock=clock,
        ))


@pytest.fixture
def public_data(tmp_path):
    return PublicFixture(tmp_path)
