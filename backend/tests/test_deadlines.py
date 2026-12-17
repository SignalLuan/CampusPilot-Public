import pytest

from conftest import annotation, deadline


@pytest.mark.parametrize("deadlines,want_deadline,want_status", [
    ([], None, "unknown"),
    ([deadline(raw="12月1日，年份未说明")], None, "unknown"),
    ([deadline("2026-12-01", kind="admitted_participant_confirmation")], None, "unknown"),
    ([deadline("2026-12-01", kind="other")], None, "unknown"),
    ([deadline("2026-11-24")], "2026-11-24", "expired"),
    ([deadline("2026-11-25")], "2026-11-25", "unknown"),
    ([deadline("2026-11-26")], "2026-11-26", "open"),
    ([deadline("2026-11-25", "2026-11-25T11:59:59+08:00")], "2026-11-25T11:59:59+08:00", "expired"),
    ([deadline("2026-11-25", "2026-11-25T12:00:00+08:00")], "2026-11-25T12:00:00+08:00", "expired"),
    ([deadline("2026-11-25", "2026-11-25T12:00:01+08:00")], "2026-11-25T12:00:01+08:00", "open"),
    ([deadline("2026-11-25", "2026-11-25T05:00:00Z")], "2026-11-25T05:00:00Z", "open"),
    ([deadline("2026-11-20", kind="admitted_participant_confirmation"),
      deadline("2026-12-01"), deadline("2026-11-24", kind="application_materials_submission")],
     "2026-11-24", "expired"),
    ([deadline("2026-11-25", "2026-11-25T18:00:00+08:00"), deadline("2026-11-25")],
     "2026-11-25", "unknown"),
])
def test_only_known_application_cutoffs_drive_status(public_data, deadlines, want_deadline, want_status):
    extraction = annotation()
    extraction["deadlines"] = deadlines
    public_data.add(extraction=extraction)
    body = public_data.client().get("/api/v1/opportunities/synthetic_001").json()
    assert body["item"]["application_deadline"] == want_deadline
    assert body["item"]["temporal_status"] == want_status
    assert body["extraction"]["deadlines"] == deadlines
