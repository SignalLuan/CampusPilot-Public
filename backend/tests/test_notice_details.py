"""Real-route regression coverage for the optional public notice supplement."""

from copy import deepcopy
from pathlib import Path
import sys

import pytest


SOURCE_TEXT = (
    "岗位甲：在合成校区协助报到，招募 12 人。\n\n"
    "岗位乙：12月2日至3日于合成场馆服务，招募 8 人。\n\n"
    "公开报名：https://example.edu.cn/forms/public-apply\n"
    "公开咨询邮箱：public@example.edu.cn。"
)


def supplement():
    return {
        "schema_version": 1,
        "summary": {"location": "按岗位安排，见详情", "schedule": "按岗位分阶段安排", "capacity": "两类岗位分别招募"},
        "sections": [{
            "id": "service-roles", "title": "岗位与安排",
            "items": [{
                "title": "岗位甲",
                "facts": [{"label": "地点与名额", "value": "在合成校区协助报到，招募 12 人。"}],
                "links": [{"label": "公开报名", "url": "https://example.edu.cn/forms/public-apply"}],
                "evidence": [{"excerpt": "岗位甲：在合成校区协助报到，招募 12 人。"},
                             {"excerpt": "公开报名：https://example.edu.cn/forms/public-apply"}],
            }, {
                "title": "岗位乙",
                "facts": [{"label": "时间与安排", "value": "12月2日至3日于合成场馆服务，招募 8 人。"}],
                "links": [],
                "evidence": [{"excerpt": "岗位乙：12月2日至3日于合成场馆服务，招募 8 人。"}],
            }],
        }],
        "coverage": {
            "body_scope": "已整理保存正文中的岗位、报名链接与公开咨询邮箱",
            "unread": ["合成图片中的其他规则尚未读取"],
            "omitted": ["导航、页脚"],
            "not_stated": ["costs", "workload"],
            "contact_status": "published",
        },
    }


def add_notice(public_data, details=None):
    directory = public_data.add()
    (directory / "source.txt").write_text(SOURCE_TEXT, encoding="utf-8")
    public_data.write_json(directory / "notice_details.json", supplement() if details is None else details)
    return directory


def assert_unavailable(public_data):
    client = public_data.client()
    for path in ("/api/v1/opportunities", "/api/v1/opportunities/synthetic_001"):
        response = client.get(path)
        assert response.status_code == 503
        assert response.json() == {"error": {"code": "data_unavailable", "message": "公开样本暂不可用"}}
        assert str(public_data.root) not in response.text


def test_real_routes_preserve_supplement_and_keep_v2_fields_unchanged(public_data):
    add_notice(public_data)
    client = public_data.client()
    response = client.get("/api/v1/opportunities/synthetic_001")
    assert response.status_code == 200
    body = response.json()
    assert body.get("notice_details") == supplement()
    assert body["item"]["content_summary"] == {
        "location": "按岗位安排，见详情", "schedule": "按岗位分阶段安排", "capacity": "两类岗位分别招募",
    }
    assert client.get("/api/v1/opportunities").json()["items"][0]["content_summary"] == body["item"]["content_summary"]
    assert body["item"]["location"] is None
    assert body["item"]["application_deadline"] is None
    assert body["item"]["event_start_date"] == "2026-12-15"
    assert len(body["extraction"]) == 18
    assert body["extraction"]["capacity"] == {"maximum": None, "guaranteed_places": None, "evidence": []}
    assert body["item"]["model_tested"] is False
    assert body["source"]["text"] == SOURCE_TEXT


def test_missing_optional_file_returns_explicit_nulls(public_data):
    public_data.add()
    client = public_data.client()
    detail = client.get("/api/v1/opportunities/synthetic_001").json()
    assert "notice_details" in detail and detail["notice_details"] is None
    assert "content_summary" in detail["item"] and detail["item"]["content_summary"] is None
    listing = client.get("/api/v1/opportunities").json()
    assert "content_summary" in listing["items"][0] and listing["items"][0]["content_summary"] is None


def test_supplement_reads_only_the_registered_fixed_file_once(public_data, monkeypatch):
    directory = add_notice(public_data)
    other = public_data.samples / "unregistered"
    other.mkdir()
    public_data.write_json(other / "notice_details.json", {"unregistered": True})
    allowed = {
        public_data.catalog_path.resolve(),
        (directory / "annotation.v2.json").resolve(),
        (directory / "source_metadata.json").resolve(),
        (directory / "source.txt").resolve(),
        (directory / "notice_details.json").resolve(),
        (Path(__file__).resolve().parents[2] / "contracts/opportunity-extraction.schema.json").resolve(),
    }
    original = Path.read_text
    reads = []

    def registered_read(path, *args, **kwargs):
        assert path.resolve() in allowed
        reads.append(path.resolve())
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", registered_read)
    client = public_data.client()
    assert client.get("/api/v1/opportunities").status_code == 200
    assert client.get("/api/v1/opportunities/synthetic_001").status_code == 200
    assert set(reads) == allowed
    assert len(reads) == len(allowed)


@pytest.mark.parametrize("details", [None, [], "not an object", {"schema_version": 1}])
def test_non_object_or_incomplete_supplement_fails_closed(public_data, details):
    directory = public_data.add()
    public_data.write_json(directory / "notice_details.json", details)
    assert_unavailable(public_data)


@pytest.mark.parametrize("path,value", [
    (("schema_version",), True),
    (("schema_version",), 2),
    (("summary", "location"), 123),
    (("summary", "location"), " "),
    (("summary", "location"), "x" * 1001),
    (("summary", "extra"), "forbidden"),
    (("extra",), "forbidden"),
    (("sections",), []),
    (("sections", 0, "id"), "Bad_ID"),
    (("sections", 0, "id"), "a\n"),
    (("sections", 0, "title"), " "),
    (("sections", 0, "extra"), "forbidden"),
    (("sections", 0, "items"), []),
    (("sections", 0, "items", 0, "extra"), "forbidden"),
    (("sections", 0, "items", 0, "facts", 0, "value"), 12),
    (("sections", 0, "items", 0, "facts", 0, "value"), " "),
    (("sections", 0, "items", 0, "facts", 0, "extra"), "forbidden"),
    (("sections", 0, "items", 0, "links", 0, "extra"), "forbidden"),
    (("sections", 0, "items", 0, "evidence"), []),
    (("sections", 0, "items", 0, "evidence", 0, "extra"), "forbidden"),
    (("coverage", "contact_status"), "confirmed"),
    (("coverage", "not_stated"), ["unknown_field"]),
    (("coverage", "unread"), [" "]),
    (("coverage", "omitted"), [123]),
    (("coverage", "extra"), "forbidden"),
])
def test_malformed_supplement_fields_fail_closed(public_data, path, value):
    details = supplement()
    parent = details
    for key in path[:-1]:
        parent = parent[key]
    parent[path[-1]] = value
    add_notice(public_data, details)
    assert_unavailable(public_data)


def test_duplicate_section_ids_fail_closed(public_data):
    details = supplement()
    details["sections"].append(deepcopy(details["sections"][0]))
    add_notice(public_data, details)
    assert_unavailable(public_data)


@pytest.mark.parametrize("field,value", [
    ("facts", "在合成校区协助报到，招募 99 人。"),
    ("links", "https://example.edu.cn/unrelated"),
])
def test_fact_values_and_link_destinations_must_appear_in_saved_source(public_data, field, value):
    details = supplement()
    key = "value" if field == "facts" else "url"
    details["sections"][0]["items"][0][field][0][key] = value
    add_notice(public_data, details)
    assert_unavailable(public_data)


@pytest.mark.parametrize("raw_json", [
    '{"schema_version":', 'NaN',
    pytest.param('[' * 30000 + '0' + ']' * 30000, id="excessive-nesting"),
])
def test_invalid_json_supplement_fails_closed(public_data, raw_json):
    directory = public_data.add()
    (directory / "notice_details.json").write_text(raw_json, encoding="utf-8")
    assert_unavailable(public_data)


@pytest.mark.parametrize("url", [
    "file:///C:/private", "javascript:alert(1)", "https://user:secret@example.edu.cn/a",
    "http://127.0.0.1/private", "http://[::1]/private", "http://10.0.0.1/a",
    "http://localhost/a", "http://example.local/a", "http://2130706433/a",
    "https://example.edu.cn\\@localhost/a", "https://example.edu.cn/a\nsecret",
])
def test_supplement_unsafe_public_links_fail_closed(public_data, url):
    details = supplement()
    details["sections"][0]["items"][0]["links"][0]["url"] = url
    directory = add_notice(public_data, details)
    # Make the destination locatable, so only the public-URL boundary can reject
    # it. A missing-source check must not hide a removed safety validator.
    (directory / "source.txt").write_text(SOURCE_TEXT + "\n公开合成链接：" + url, encoding="utf-8")
    assert_unavailable(public_data)


@pytest.mark.parametrize("excerpt", [
    " ", "岗位甲：在合成校区协助报到，招募 99 人。",
    "岗位甲：在合成校区协助报到，招募 12 人。岗位乙：12月2日至3日于合成场馆服务，招募 8 人。",
])
def test_unlocatable_or_concatenated_evidence_fails_closed(public_data, excerpt):
    details = supplement()
    details["sections"][0]["items"][0]["evidence"][0]["excerpt"] = excerpt
    add_notice(public_data, details)
    assert_unavailable(public_data)


def test_oversized_supplement_file_fails_closed(public_data):
    directory = add_notice(public_data)
    with (directory / "notice_details.json").open("a", encoding="utf-8") as handle:
        handle.write(" " * (1024 * 1024))
    assert_unavailable(public_data)


@pytest.mark.parametrize("dangling", [False, True])
def test_symlinked_optional_file_including_dangling_is_not_treated_as_missing(public_data, dangling):
    directory = public_data.add()
    destination = public_data.root / "outside.json"
    if not dangling:
        public_data.write_json(destination, supplement())
    try:
        (directory / "notice_details.json").symlink_to(destination)
    except OSError:
        pytest.skip("Windows account lacks symlink creation permission")
    assert_unavailable(public_data)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows junction boundary")
def test_windows_junction_at_optional_file_fails_closed(public_data):
    import _winapi

    directory = public_data.add()
    outside = public_data.root / "outside"
    outside.mkdir()
    junction = directory / "notice_details.json"
    _winapi.CreateJunction(str(outside), str(junction))
    assert junction.is_junction()
    assert_unavailable(public_data)
