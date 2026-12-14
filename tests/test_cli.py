import json
import subprocess
import sys
from pathlib import Path

import pytest

from jobhunt.cli import EXIT_BLOCKED, EXIT_ERROR, EXIT_OK, EXIT_REVIEW, main


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "me"
    monkeypatch.setenv("JOBHUNT_HOME", str(path))
    monkeypatch.setenv("NO_COLOR", "1")
    assert main(["init"]) == EXIT_OK
    return path


def test_init_shows_setup_shortcuts(tmp_path, capsys):
    assert main(["--home", str(tmp_path / "me"), "init"]) == EXIT_OK
    output = capsys.readouterr().out
    assert "$jobhunt-setup" in output
    assert "/setup" in output


def test_init_twice_needs_force(home, capsys):
    assert main(["init"]) == EXIT_ERROR
    assert "--force" in capsys.readouterr().err
    assert main(["init", "--force"]) == EXIT_OK


def test_screen_exit_codes(home, tmp_path):
    clean = tmp_path / "clean.md"
    clean.write_text("Remote. TypeScript.")
    bad = tmp_path / "bad.md"
    bad.write_text("Hybrid, 3 days in office.")
    assert main(["screen", str(clean)]) == EXIT_OK
    assert main(["screen", str(bad)]) == EXIT_BLOCKED
    assert main(["screen", str(clean), "--warn", "typescript"]) == EXIT_REVIEW


def test_screen_json(home, tmp_path, capsys):
    post = tmp_path / "p.md"
    post.write_text("Relocation to Berlin required.")
    main(["screen", str(post), "--json"])
    data = json.loads(capsys.readouterr().out)
    assert data["verdict"] == "reject"
    assert data["hits"][0]["term"] == "relocat*"


def test_lint_kind(home, tmp_path):
    note = tmp_path / "note.txt"
    note.write_text("x" * 250)
    assert main(["lint", str(note), "--kind", "linkedin_note"]) == EXIT_BLOCKED
    assert main(["lint", str(note)]) == EXIT_OK
    assert main(["lint", str(note), "--kind", "nope"]) == EXIT_ERROR


def test_track_flow(home, capsys):
    assert (
        main(["track", "add", "--company", "Acme", "--role", "Engineer", "--url", "https://x.io/1"])
        == EXIT_OK
    )
    assert main(["track", "add", "--company", "acme inc", "--role", "Other"]) == EXIT_BLOCKED
    assert main(["track", "find", "Acme"]) == EXIT_REVIEW
    assert main(["track", "find", "Globex"]) == EXIT_OK
    assert main(["track", "set", "acme-engineer", "--stage", "interviewing", "--note", "call Tue"]) == EXIT_OK
    assert main(["status"]) == EXIT_OK
    assert "Interviewing (1)" in (home / "STATUS.md").read_text()


def test_ask(home, capsys):
    assert main(["ask", "--posted", "90k-160k", "--period", "year"]) == EXIT_OK
    assert "125,000" in capsys.readouterr().out
    assert main(["ask", "--posted", "10-20", "--period", "hour"]) == EXIT_REVIEW


def test_cv_html_only(home):
    assert main(["cv", "build", "--html-only"]) == EXIT_OK
    assert list((home / "cvs").glob("*.html"))


def test_doctor_flags_example_persona(home, capsys):
    main(["doctor"])
    assert "example persona" in capsys.readouterr().out


def test_concurrent_processes_can_claim_a_posting_only_once(home):
    assert main(["track", "add", "--company", "Demo", "--role", "Engineer", "--stage", "found"]) == EXIT_OK
    cmd = [sys.executable, "-m", "jobhunt", "track", "claim", "demo-engineer"]
    workers = [subprocess.Popen(cmd, cwd=Path(__file__).resolve().parents[1] / "src") for _ in range(4)]
    for worker in workers:
        worker.communicate(timeout=15)
    assert sorted(worker.returncode for worker in workers) == [
        EXIT_OK,
        EXIT_BLOCKED,
        EXIT_BLOCKED,
        EXIT_BLOCKED,
    ]
    assert (
        main(["track", "set", "demo-engineer", "--stage", "pending", "--note", "Checking receipt"]) == EXIT_OK
    )
    assert main(["track", "claim", "demo-engineer"]) == EXIT_BLOCKED


def test_confirm_updates_only_a_pending_attempt_and_refreshes_dashboard(home):
    assert main(["track", "add", "--company", "Demo", "--role", "Engineer", "--stage", "found"]) == EXIT_OK
    confirm = ["track", "confirm", "demo-engineer", "--note", "Receipt for this role"]
    assert main(confirm) == EXIT_BLOCKED
    assert main(["track", "set", "demo-engineer", "--stage", "pending", "--note", "CV prepared"]) == EXIT_OK
    assert main(confirm) == EXIT_BLOCKED
    assert main(["track", "claim", "demo-engineer"]) == EXIT_OK
    assert main(confirm) == EXIT_OK
    assert "Applied, waiting (1)" in (home / "STATUS.md").read_text()
    first = (home / "tracker.csv").read_bytes()
    assert main(confirm) == EXIT_OK
    assert (home / "tracker.csv").read_bytes() == first
    assert main(["track", "set", "demo-engineer", "--stage", "interviewing"]) == EXIT_OK
    assert main(confirm) == EXIT_OK
    assert "Interviewing (1)" in (home / "STATUS.md").read_text()
    assert main(["track", "claim", "demo-engineer"]) == EXIT_BLOCKED


def test_receipt_for_preexisting_pending_attempt(home):
    path = home / "tracker.csv"
    path.write_text("id,company,role,stage,notes\nold,Demo,Engineer,pending,Sent awaiting confirmation\n")
    assert main(["track", "confirm", "old", "--legacy-attempt", "--date", "2025-01-03"]) == EXIT_OK
    assert "Applied, waiting (1)" in (home / "STATUS.md").read_text()


def test_track_set_if_stage_blocks_a_stale_session(home):
    assert main(["track", "add", "--company", "Demo", "--role", "Engineer", "--stage", "found"]) == EXIT_OK
    assert main(["track", "claim", "demo-engineer"]) == EXIT_OK
    assert main(["track", "confirm", "demo-engineer"]) == EXIT_OK
    stale = [
        "track",
        "set",
        "demo-engineer",
        "--stage",
        "pending",
        "--note",
        "CV prepared",
        "--if-stage",
        "found",
    ]
    assert main(stale) == EXIT_BLOCKED
    assert main(["status"]) == EXIT_OK
    assert "Applied, waiting (1)" in (home / "STATUS.md").read_text()


def test_claim_blocks_legacy_pending_attempt(home):
    path = home / "tracker.csv"
    path.write_text(
        "id,company,role,stage,notes\nold,Demo,Engineer,pending,Submission awaiting confirmation\n"
    )
    assert main(["track", "claim", "old"]) == EXIT_BLOCKED


def test_release_and_by_user_confirm_from_the_cli(home):
    assert main(["track", "add", "--company", "Demo", "--role", "Engineer", "--stage", "found"]) == EXIT_OK
    assert main(["track", "claim", "demo-engineer"]) == EXIT_OK
    assert main(["track", "release", "demo-engineer", "--note", "Login wall, nothing sent"]) == EXIT_OK
    assert main(["track", "confirm", "demo-engineer"]) == EXIT_BLOCKED
    assert main(["track", "confirm", "demo-engineer", "--by-user"]) == EXIT_OK
    assert "Applied, waiting (1)" in (home / "STATUS.md").read_text()
