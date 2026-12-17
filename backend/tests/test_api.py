from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import sys

import pytest

from conftest import annotation, deadline


def test_health_and_empty_catalog_are_read_only_preview(public_data):
    client = public_data.client()
    assert client.get("/api/v1/health").json() == {
        "status": "ok", "service": "CampusPilot", "mode": "public_sample_preview",
    }
    response = client.get("/api/v1/opportunities")
    assert response.status_code == 200
    assert response.json() == {
        "items": [], "total": 0, "as_of": "2026-11-25",
        "data_mode": "reviewed_public_samples",
    }
    assert client.post("/api/v1/opportunities", json={}).status_code == 405


def test_list_and_detail_match_contract_preserve_extraction_and_literal_source(public_data):
    extraction = annotation()
    extraction["deadlines"] = [deadline("2026-12-01", "2026-12-01T12:00:00+08:00")]
    public_data.add(extraction=extraction, model_tested=True)
    client = public_data.client()
    listing = client.get("/api/v1/opportunities").json()
    item = {
        "id": "synthetic_001", "title": "公开合成学术营通知", "category": "学术营",
        # Additive projection; the original extraction category above stays as it was.
        "primary_category": "科研升学",
        "publisher": "合成学院", "location": None, "published_date": "2026-11-01",
        "application_deadline": "2026-12-01T12:00:00+08:00",
        "event_start_date": "2026-12-15", "event_end_date": "2026-12-16",
        "temporal_status": "open", "source_url": "https://example.edu.cn/public/notice",
        "annotation_status": "reference_reviewed", "model_tested": True,
        "manual_review_required": True, "content_summary": None, "deadline_conflict": False,
    }
    assert listing == {
        "items": [item], "total": 1, "as_of": "2026-11-25",
        "data_mode": "reviewed_public_samples",
    }
    response = client.get("/api/v1/opportunities/synthetic_001")
    assert response.status_code == 200
    assert response.json() == {
        "item": item, "extraction": extraction,
        "source": {"url": "https://example.edu.cn/public/notice",
                   "published_date": "2026-11-01", "text": "已审阅的合成公开通知正文。"},
        "notice_details": None,
        "as_of": "2026-11-25", "data_mode": "reviewed_public_samples",
    }


def test_filters_apply_before_total_without_assuming_catalog_size(public_data):
    first = annotation()
    first["title"] = "遥感学术营"
    first["deadlines"] = [deadline("2026-11-24")]
    public_data.add("a", first)
    second = annotation()
    second["category_label"] = "竞赛"
    second["title"] = "ROBOT 合成比赛"
    second["deadlines"] = [deadline("2026-12-01")]
    public_data.add("b", second)
    public_data.add("c")
    public_data.add("d")
    client = public_data.client()
    assert client.get("/api/v1/opportunities").json()["total"] == 4
    for query in ("q=robot", "category=竞赛", "q=合成&category=竞赛"):
        body = client.get(f"/api/v1/opportunities?{query}").json()
        assert body["total"] == 1
        assert body["items"][0]["id"] == "b"
    assert client.get("/api/v1/opportunities?q=不存在").json()["total"] == 0


@pytest.mark.parametrize("query", ["q=" + "x" * 101, "category=invalid"])
def test_invalid_queries_return_safe_errors(public_data, query):
    response = public_data.client().get("/api/v1/opportunities?" + query)
    assert response.status_code == 422
    assert response.json() == {"error": {"code": "invalid_request", "message": "请求参数无效"}}
    assert "x" * 101 not in response.text


def test_missing_and_traversal_ids_never_become_disk_paths(public_data, monkeypatch):
    public_data.add()
    client = public_data.client()
    assert client.get("/api/v1/opportunities").status_code == 200
    with monkeypatch.context() as patch:
        def forbidden_read(*args, **kwargs):
            pytest.fail("A request must not read any file after the reviewed snapshot is loaded")
        patch.setattr(Path, "read_text", forbidden_read)
        for sample_id in ("missing", "..%5C.env", "%2E%2E%2F.env", "runtime_data", "profiles"):
            response = client.get("/api/v1/opportunities/" + sample_id)
            assert response.status_code == 404
            assert response.json() == {"error": {"code": "not_found", "message": "未找到该公告"}}


def test_only_registered_public_files_are_read(public_data, monkeypatch):
    directory = public_data.add()
    # Synthetic sentinels only; no real private file is touched by this test.
    (public_data.root / ".env").write_text("SYNTHETIC_DO_NOT_READ=1", encoding="utf-8")
    (public_data.root / "runtime_data").mkdir()
    (public_data.samples / "unregistered").mkdir()
    allowed = {
        public_data.catalog_path.resolve(),
        (directory / "annotation.v2.json").resolve(),
        (directory / "source_metadata.json").resolve(),
        (directory / "source.txt").resolve(),
        (Path(__file__).resolve().parents[2] / "contracts/opportunity-extraction.schema.json").resolve(),
    }
    original = Path.read_text
    reads = []
    def reviewed_read(path, *args, **kwargs):
        assert path.resolve() in allowed
        reads.append(path.resolve())
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", reviewed_read)
    client = public_data.client()
    assert client.get("/api/v1/opportunities").json()["total"] == 1
    assert set(reads) == allowed


@pytest.mark.parametrize("mutate", [
    lambda a: a.pop("costs"),
    lambda a: a.update(published_date="2026-02-30"),
    lambda a: a.update(category_label="invalid"),
])
def test_schema_invalid_seed_fails_with_controlled_error(public_data, mutate):
    extraction = annotation()
    mutate(extraction)
    public_data.add(extraction=extraction)
    response = public_data.client().get("/api/v1/opportunities")
    assert response.status_code == 503
    assert response.json() == {"error": {"code": "data_unavailable", "message": "公开样本暂不可用"}}
    assert str(public_data.root) not in response.text


@pytest.mark.parametrize("field,value", [
    ("directory", "../private"), ("directory", "nested/sample"),
    ("directory", "nested\\sample"), ("directory", "C:\\private"),
    ("annotation_file", "../../.env"), ("annotation_file", "expected.json"),
    ("annotation_status", "unreviewed"), ("model_tested", "true"),
])
def test_unsafe_registry_is_rejected_before_reading_sample_files(public_data, field, value):
    public_data.add(**{field: value})
    response = public_data.client().get("/api/v1/opportunities")
    assert response.status_code == 503
    assert str(public_data.root) not in response.text


def test_duplicate_registry_ids_fail_closed(public_data):
    public_data.add()
    public_data.entries.append(deepcopy(public_data.entries[0]))
    public_data.write_catalog()
    assert public_data.client().get("/api/v1/opportunities").status_code == 503


@pytest.mark.parametrize("url", [
    "file:///C:/private", "javascript:alert(1)", "https://user:secret@example.edu.cn/a",
    "http://127.0.0.1/private", "http://[::1]/private", "http://10.0.0.1/a",
    "http://localhost/a", "http://example.local/a", "http://2130706433/a",
    "https://example.edu.cn\\@localhost/a", "https://example.edu.cn/a\nsecret",
])
def test_non_public_source_urls_are_not_returned(public_data, url):
    directory = public_data.add()
    public_data.write_json(directory / "source_metadata.json", {
        "source_url": url, "http_status": 200,
        "annotation_status": "reference_reviewed",
    })
    response = public_data.client().get("/api/v1/opportunities")
    assert response.status_code == 503
    assert url not in response.text


def test_unreviewed_source_metadata_fails_closed(public_data):
    directory = public_data.add()
    public_data.write_json(directory / "source_metadata.json", {
        "source_url": "https://example.edu.cn/a", "http_status": 200,
        "annotation_status": "not_reviewed",
    })
    assert public_data.client().get("/api/v1/opportunities").status_code == 503


def test_as_of_uses_beijing_date_and_clock_is_not_frozen_with_snapshot(public_data):
    extraction = annotation()
    extraction["deadlines"] = [deadline("2026-11-26")]
    public_data.add(extraction=extraction)
    moments = iter([
        datetime(2026, 11, 25, 15, 59, tzinfo=timezone.utc),
        datetime(2026, 11, 25, 16, 0, tzinfo=timezone.utc),
    ])
    client = public_data.client(clock=lambda: next(moments))
    before = client.get("/api/v1/opportunities").json()
    after = client.get("/api/v1/opportunities").json()
    assert before["as_of"] == "2026-11-25"
    assert before["items"][0]["temporal_status"] == "open"
    assert after["as_of"] == "2026-11-26"
    assert after["items"][0]["temporal_status"] == "unknown"


def test_server_errors_never_return_exception_text(public_data):
    public_data.add()
    def broken_clock():
        raise RuntimeError("SYNTHETIC_SECRET C:\\private\\sample.txt")
    response = public_data.client(clock=broken_clock).get("/api/v1/opportunities")
    assert response.status_code == 500
    assert response.json() == {"error": {"code": "internal_error", "message": "服务暂时不可用"}}


@pytest.mark.skipif(sys.platform != "win32", reason="Windows junction boundary")
def test_windows_directory_junction_fails_closed(public_data):
    import _winapi
    public_data.add()
    outside = public_data.root / "outside"
    outside.mkdir()
    junction = public_data.samples / "junction"
    _winapi.CreateJunction(str(outside), str(junction))
    assert junction.is_junction()
    public_data.entries[0]["directory"] = "junction"
    public_data.write_catalog()
    assert public_data.client().get("/api/v1/opportunities").status_code == 503


@pytest.mark.parametrize("target", ["directory", "source.txt", "source_metadata.json", "annotation.v2.json"])
def test_symlinked_registry_content_fails_closed(public_data, target):
    directory = public_data.add()
    outside = public_data.root / "outside"
    outside.mkdir()
    if target == "directory":
        link = public_data.samples / "linked"
        destination = outside
        public_data.entries[0]["directory"] = "linked"
        public_data.write_catalog()
    else:
        link = directory / target
        destination = outside / target
        destination.write_text("SYNTHETIC_UNREVIEWED", encoding="utf-8")
        link.unlink()
    try:
        link.symlink_to(destination, target_is_directory=(target == "directory"))
    except OSError:
        pytest.skip("Windows account lacks symlink creation permission")
    assert public_data.client().get("/api/v1/opportunities").status_code == 503


def test_cors_allows_only_the_two_loopback_frontend_origins(public_data):
    client = public_data.client()
    for origin in ("http://127.0.0.1:3000", "http://localhost:3000"):
        response = client.get("/api/v1/health", headers={"Origin": origin})
        assert response.headers["access-control-allow-origin"] == origin
        assert "access-control-allow-credentials" not in response.headers
    for origin in ("https://example.edu.cn", "http://127.0.0.1:3001", "null"):
        response = client.get("/api/v1/health", headers={"Origin": origin})
        assert "access-control-allow-origin" not in response.headers
    response = client.options("/api/v1/opportunities", headers={
        "Origin": "http://127.0.0.1:3000", "Access-Control-Request-Method": "POST",
    })
    assert response.status_code == 400


@pytest.mark.parametrize("status", ["open", "expired", "unknown", "future"])
def test_removed_deadline_query_is_ignored_for_all_articles(public_data, status):
    expired = annotation()
    expired["deadlines"] = [deadline("2026-11-24")]
    public_data.add("expired", expired)
    opened = annotation()
    opened["deadlines"] = [deadline("2026-12-01")]
    public_data.add("open", opened)
    public_data.add("unknown")
    client = public_data.client()
    response = client.get(f"/api/v1/opportunities?temporal_status={status}")
    assert response.status_code == 200
    assert {item["id"] for item in response.json()["items"]} == {"expired", "open", "unknown"}
