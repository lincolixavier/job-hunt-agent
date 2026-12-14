from datetime import date

import pytest

from jobhunt.tracker import (
    DuplicateError,
    SubmissionBlocked,
    Tracker,
    TrackerError,
    company_key,
    render_status,
    url_key,
)


def test_company_key_ignores_suffixes_and_case():
    assert company_key("Acme Inc.") == company_key("ACME") == "acme"
    assert company_key("Tech") == "tech"


def test_url_key_ignores_apply_suffix_and_www():
    assert url_key("https://jobs.lever.co/acme/1/apply") == url_key("jobs.lever.co/acme/1")
    assert url_key("https://www.example.com/jobs/1/") == url_key("https://example.com/jobs/1")


def test_add_blocks_same_url(tmp_path):
    t = Tracker(tmp_path / "t.csv")
    t.add("Acme", "Engineer", url="https://jobs.ashbyhq.com/acme/1")
    with pytest.raises(DuplicateError):
        t.add("Other", "Engineer", url="https://jobs.ashbyhq.com/acme/1/application", force=True)


def test_one_per_company_unless_forced_or_skipped(tmp_path):
    t = Tracker(tmp_path / "t.csv")
    t.add("Acme Inc", "Engineer")
    with pytest.raises(DuplicateError):
        t.add("ACME", "Staff Engineer")
    assert t.add("ACME", "Staff Engineer", force=True)["id"] == "acme-staff-engineer"
    t.add("Beta", "Engineer", stage="skipped")
    assert t.add("Beta", "Frontend")["stage"] == "applied"


def test_update_appends_dated_notes_and_sets_applied_on(tmp_path):
    t = Tracker(tmp_path / "t.csv")
    row = t.add("Acme", "Engineer", stage="found", on="2026-01-01")
    assert row["applied_on"] == ""
    t.update(row["id"], stage="applied", note="sent", on="2026-01-02")
    row = t.update(row["id"], note="recruiter replied", on="2026-01-05")
    assert row["applied_on"] == "2026-01-02"
    assert row["notes"] == "2026-01-02: sent | 2026-01-05: recruiter replied"
    with pytest.raises(TrackerError):
        t.update(row["id"], stage="ghosted")


def test_find_by_company_role_and_url(tmp_path):
    t = Tracker(tmp_path / "t.csv")
    t.add("Acme", "Platform Engineer", url="https://jobs.lever.co/acme/9")
    assert len(t.find("acme")) == 1
    assert len(t.find("platform")) == 1
    assert len(t.find("https://jobs.lever.co/acme/9/apply")) == 1
    assert t.find("globex") == []


def test_ids_are_unique(tmp_path):
    t = Tracker(tmp_path / "t.csv")
    a = t.add("Acme", "Engineer", force=True)
    b = t.add("Acme", "Engineer", force=True)
    assert a["id"] != b["id"]


def test_status_groups_and_flags_stale(tmp_path):
    t = Tracker(tmp_path / "t.csv")
    t.add("Old", "Engineer", on="2026-01-01")
    t.add("Fresh", "Engineer", on="2026-02-01")
    t.add("Need", "Engineer", stage="pending", note="record a Loom")
    t.add("Gone", "Engineer", stage="rejected")
    text = render_status(t.load(), stale_days=21, ref=date(2026, 2, 5))
    assert "## Needs you (1)" in text
    assert "## Applied, waiting (2)" in text
    assert "1 without news for 21+ days" in text
    assert "Gone (rejected" in text


def test_greenhouse_embedded_roles_survive_deduplication(tmp_path):
    tracker = Tracker(tmp_path / "tracker.csv")
    url = "https://example.com/careers?gh_jid="
    first = tracker.add("Demo", "Frontend", url + "100&utm_source=news")
    second = tracker.add("Demo", "Backend", url + "101", force=True)
    assert tracker.find(url + "100&gh_src=ref&source=referral") == [first]
    assert tracker.find(url + "101") == [second]
    with pytest.raises(DuplicateError):
        tracker.add("Demo", "Frontend", url + "100", force=True)


def test_hosted_greenhouse_ignores_redundant_gh_jid_even_when_forced(tmp_path):
    tracker = Tracker(tmp_path / "tracker.csv")
    first = tracker.add("Demo", "Engineer", "https://boards.greenhouse.io/demo/jobs/123", stage="found")
    for same in [
        "https://boards.greenhouse.io/demo/jobs/123?gh_jid=123",
        "https://job-boards.greenhouse.io/demo/jobs/123?gh_src=ref",
        "https://boards.greenhouse.io/embed/job_app?for=demo&token=123",
    ]:
        assert tracker.find(same) == [first]
        with pytest.raises(DuplicateError):
            tracker.add("Demo", "Engineer", same, stage="found", force=True)
    assert url_key("https://boards.greenhouse.io/embed/job_app?for=demo&token=124") != url_key(
        "https://boards.greenhouse.io/embed/job_app?for=demo&token=123"
    )


def test_generic_urls_keep_unknown_params_and_known_portals_use_the_job_id(tmp_path):
    url = "https://example.com/careers?opening=100"
    assert url_key(url) != url_key("https://example.com/careers?opening=101")
    assert url_key(url) == url_key(url + "&utm_source=x&gh_src=y&lang=en")
    view = "https://www.linkedin.com/jobs/view/123"
    assert url_key(view) == url_key(view + "/?alternateChannel=search&lang=en")
    assert url_key(url, strict=True) != url_key(url + "&lang=en", strict=True)
    assert url_key(url, strict=True) == url_key(url + "&utm_source=x", strict=True)
    assert url_key("https://jobs.lever.co/acme/1/apply?lever-source=x&foo=1") == url_key(
        "jobs.lever.co/acme/1"
    )
    assert url_key("https://jobs.ashbyhq.com/acme/2/application?x=1") == url_key(
        "https://jobs.ashbyhq.com/acme/2"
    )
    tracker = Tracker(tmp_path / "tracker.csv")
    first = tracker.add("Demo", "Frontend", url)
    second = tracker.add("Demo", "Backend", "https://example.com/careers?opening=101", force=True)
    assert tracker.find("https://example.com/careers?opening=101") == [second]
    assert tracker.find(url + "&utm_source=news") == [first]


HEADER = "id,company,role,url,portal,stage,applied_on,salary_ask,cv,notes,updated,submission_started\n"


def test_claim_stops_while_the_same_posting_has_another_row(tmp_path):
    path = tmp_path / "tracker.csv"
    path.write_text(
        HEADER
        + "a,Demo,Engineer,https://boards.greenhouse.io/demo/jobs/123,,found,,,,,2025-01-02,\n"
        + "b,Demo,Engineer 2,https://boards.greenhouse.io/demo/jobs/123?gh_jid=123,,found,,,,,2025-01-02,\n"
    )
    tracker = Tracker(path)
    for row_id in ("a", "b"):
        with pytest.raises(SubmissionBlocked):
            tracker.claim(row_id)
    tracker.update("b", stage="skipped", note="Duplicate of a")
    assert tracker.claim("a")["submission_started"]
    with pytest.raises(SubmissionBlocked):
        tracker.claim("b")


def test_attempt_documented_in_notes_needs_reconciling_after_column_migration(tmp_path):
    path = tmp_path / "tracker.csv"
    path.write_text(
        HEADER
        + "old,Demo,Engineer,,,pending,,,,2025-01-02: Submission awaiting confirmation,2025-01-02,\n"
        + "prep,Globex,Engineer,,,pending,,,,2025-01-02: CV prepared,2025-01-02,\n"
    )
    tracker = Tracker(path)
    with pytest.raises(SubmissionBlocked):
        tracker.claim("old")
    assert tracker.claim("old", reconciled=True)["submission_started"]
    assert tracker.claim("prep")["submission_started"]


def test_legacy_pending_row_needs_reconciling_before_claim(tmp_path):
    path = tmp_path / "tracker.csv"
    path.write_text(
        "id,company,role,url,portal,stage,applied_on,salary_ask,cv,notes,updated\n"
        "old,Demo,Engineer,,,pending,,,,2025-01-02: Submission awaiting confirmation,2025-01-02\n"
        "loom,Hooli,Staff,,,pending,,,,2025-01-02: needs a Loom video,2025-01-02\n"
    )
    tracker = Tracker(path)
    tracker.add("Other", "Engineer", stage="found")  # rewriting the file keeps the marker
    with pytest.raises(SubmissionBlocked):
        tracker.claim("old")
    with pytest.raises(SubmissionBlocked):
        tracker.confirm("old", "Receipt")
    assert tracker.confirm("old", "Receipt", "2025-01-03", legacy_attempt=True)["stage"] == "applied"
    assert tracker.get("old")["applied_on"] == "2025-01-03"
    assert tracker.claim("loom", reconciled=True)["submission_started"]
    with pytest.raises(SubmissionBlocked):
        tracker.claim("loom", reconciled=True)


def test_conditional_update_refuses_a_stage_changed_by_another_session(tmp_path):
    tracker = Tracker(tmp_path / "tracker.csv")
    tracker.add("Demo", "Engineer", stage="found")
    tracker.claim("demo-engineer")
    tracker.confirm("demo-engineer", "Receipt")
    with pytest.raises(SubmissionBlocked):
        tracker.update("demo-engineer", stage="pending", note="CV prepared", if_stage=["found"])
    assert tracker.get("demo-engineer")["stage"] == "applied"
    row = tracker.update("demo-engineer", stage="pending", note="Take-home test", if_stage=["applied"])
    assert row["stage"] == "pending"


def test_skipping_a_row_does_not_hide_its_possible_submission(tmp_path):
    path = tmp_path / "tracker.csv"
    url = "https://boards.greenhouse.io/demo/jobs/123"
    path.write_text(
        HEADER
        + f"a,Demo,Engineer,{url},,pending,,,,2025-01-02: Submission awaiting confirmation,2025-01-02,\n"
        + f"b,Demo,Engineer 2,{url}?gh_jid=123,,found,,,,,2025-01-02,\n"
    )
    tracker = Tracker(path)
    for row_id in ("a", "b"):
        with pytest.raises(SubmissionBlocked):
            tracker.claim(row_id)
    tracker.update("a", stage="skipped", note="Duplicate of b")
    with pytest.raises(SubmissionBlocked, match="may record a submission"):
        tracker.claim("b")
    assert tracker.claim("b", reconciled=True)["submission_started"]


def test_moving_a_row_back_to_found_keeps_its_attempt_history(tmp_path):
    path = tmp_path / "tracker.csv"
    path.write_text(
        HEADER + "a,Demo,Engineer,,,pending,,,,2025-01-02: Submission awaiting confirmation,2025-01-02,\n"
    )
    tracker = Tracker(path)
    tracker.update("a", stage="found", note="Re-shortlisted")
    with pytest.raises(SubmissionBlocked):
        tracker.claim("a")


def test_reconciled_does_not_override_a_dated_attempt_on_a_skipped_duplicate(tmp_path):
    tracker = Tracker(tmp_path / "tracker.csv")
    tracker.add("Demo", "Engineer", "https://jobs.lever.co/demo/1", stage="found")
    tracker.claim("demo-engineer")
    tracker.update("demo-engineer", stage="skipped", note="Wrong row")
    path = tracker.path
    path.write_text(
        path.read_text() + "dup,Demo,Engineer,https://jobs.lever.co/demo/1/apply,,found,,,,,2025-01-02,\n"
    )
    with pytest.raises(SubmissionBlocked, match="also tracked"):
        tracker.claim("dup", reconciled=True)


def test_ordinary_notes_do_not_block_a_claim(tmp_path):
    tracker = Tracker(tmp_path / "tracker.csv")
    for i, note in enumerate(
        ["Role sent by recruiter Jane", "not applied yet, referral pending", "must resubmit"]
    ):
        row = tracker.add(f"Co{i}", "Engineer", stage="found", note=note)
        assert tracker.claim(row["id"])["submission_started"]
    row = tracker.add("Hooli", "Staff", stage="pending", note="needs a Loom video")
    assert tracker.claim(row["id"])["submission_started"]


def test_release_reopens_a_claim_only_once_nothing_was_sent(tmp_path):
    tracker = Tracker(tmp_path / "tracker.csv")
    tracker.add("Demo", "Engineer", stage="found")
    with pytest.raises(SubmissionBlocked):
        tracker.release("demo-engineer", "nothing to release")
    tracker.claim("demo-engineer")
    row = tracker.release("demo-engineer", "Login wall before the form, submission not possible")
    assert row["stage"] == "pending" and not row["submission_started"]
    assert tracker.claim("demo-engineer")["submission_started"]
    tracker.confirm("demo-engineer", "Receipt")
    with pytest.raises(SubmissionBlocked):
        tracker.release("demo-engineer", "too late")


def test_user_submitted_handoff_can_be_confirmed(tmp_path):
    tracker = Tracker(tmp_path / "tracker.csv")
    tracker.add("Hooli", "Staff", stage="pending", note="needs a Loom video")
    with pytest.raises(SubmissionBlocked):
        tracker.confirm("hooli-staff", "Receipt")
    row = tracker.confirm("hooli-staff", "Receipt", "2025-02-01", by_user=True)
    assert row["stage"] == "applied" and row["applied_on"] == "2025-02-01"
    assert "Submitted by the user" in row["notes"]


def test_confirm_refuses_a_receipt_for_a_skipped_or_withdrawn_row(tmp_path):
    tracker = Tracker(tmp_path / "tracker.csv")
    tracker.add("Demo", "Engineer", stage="found")
    tracker.claim("demo-engineer")
    tracker.release("demo-engineer", "Login wall", stage="skipped")
    with pytest.raises(SubmissionBlocked, match="contradicts"):
        tracker.confirm("demo-engineer", "Receipt")
    tracker.update("demo-engineer", stage="withdrawn")
    with pytest.raises(SubmissionBlocked):
        tracker.confirm("demo-engineer", "Receipt", by_user=True)
    assert tracker.get("demo-engineer")["stage"] == "withdrawn"


def test_release_frees_a_claimed_row_that_left_pending(tmp_path):
    tracker = Tracker(tmp_path / "tracker.csv")
    url = "https://jobs.lever.co/acme/1"
    tracker.add("Acme", "Engineer", url, stage="found")
    tracker.claim("acme-engineer")
    tracker.update("acme-engineer", stage="skipped", note="Hard rule: on-call")
    with pytest.raises(SubmissionBlocked):
        tracker.claim("acme-engineer")
    row = tracker.release("acme-engineer", "Skipped before sending")
    assert row["stage"] == "skipped" and not row["submission_started"]
    tracker.update("acme-engineer", stage="found", note="Rule waived by the user")
    assert tracker.claim("acme-engineer")["submission_started"]


class FakeMsvcrt:
    LK_NBLCK, LK_UNLCK = 2, 0

    def __init__(self, busy: int):
        self.busy, self.calls = busy, []

    def locking(self, fd, mode, size):
        self.calls.append(mode)
        if mode == self.LK_NBLCK and self.busy:
            self.busy -= 1
            raise OSError(36, "Resource deadlock avoided")


def test_windows_lock_waits_then_unlocks(tmp_path):
    from jobhunt.tracker import _windows_lock

    fake = FakeMsvcrt(busy=3)
    with (tmp_path / "t.lock").open("a+b") as fh, _windows_lock(fake, fh, sleep=lambda _: None):
        assert fake.calls == [fake.LK_NBLCK] * 4
    assert fake.calls[-1] == fake.LK_UNLCK


def test_windows_lock_timeout_is_a_tracker_error(tmp_path):
    from jobhunt.tracker import _windows_lock

    fake = FakeMsvcrt(busy=10**9)
    with (
        (tmp_path / "t.lock").open("a+b") as fh,
        pytest.raises(TrackerError, match="held the tracker"),
        _windows_lock(fake, fh, timeout=0, sleep=lambda _: None),
    ):
        pass
    assert fake.LK_UNLCK not in fake.calls


def test_handoff_notes_about_a_submission_do_not_lock_the_row(tmp_path):
    tracker = Tracker(tmp_path / "tracker.csv")
    for i, note in enumerate(["Loom video submission required", "Portfolio must be submitted by the user"]):
        row = tracker.add(f"Co{i}", "Staff", stage="pending", note=note)
        tracker.add(f"Other{i}", "Engineer", stage="found")  # a later write must not mark it
        assert tracker.get(row["id"])["submission_started"] == ""
        assert tracker.claim(row["id"])["submission_started"]


def test_release_clears_an_unknown_mark_once_nothing_was_sent(tmp_path):
    path = tmp_path / "tracker.csv"
    path.write_text(
        HEADER + "a,Demo,Engineer,,,pending,,,,2025-01-02: Submission awaiting confirmation,2025-01-02,\n"
    )
    tracker = Tracker(path)
    row = tracker.release("a", "User checked Sent and the portal: nothing was sent")
    assert row["submission_started"] == "" and row["stage"] == "pending"
    tracker.add("Other", "Engineer", stage="found")  # the release note keeps it from being re-marked
    assert tracker.get("a")["submission_started"] == ""
    assert tracker.claim("a")["submission_started"]
