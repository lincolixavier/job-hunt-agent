from __future__ import annotations

import csv
import os
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse

FIELDS = [
    "id",
    "company",
    "role",
    "url",
    "portal",
    "stage",
    "applied_on",
    "salary_ask",
    "cv",
    "notes",
    "updated",
    "submission_started",
]
STAGES = ["found", "pending", "applied", "interviewing", "offer", "rejected", "skipped", "withdrawn"]
ACTIVE = {"found", "pending", "applied", "interviewing", "offer"}
COMPANY_SUFFIXES = r"\b(inc|llc|ltd|ltda|gmbh|s\.?a|corp|co|labs?|technologies|tech|group|hq)\b\.?"


class TrackerError(Exception):
    pass


class SubmissionBlocked(TrackerError):
    pass


class DuplicateError(TrackerError):
    def __init__(self, message: str, existing: dict):
        super().__init__(message)
        self.existing = existing


def today() -> str:
    return date.today().isoformat()


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "item"


def company_key(name: str) -> str:
    raw = re.sub(r"[^a-z0-9]", "", name.lower())
    key = re.sub(r"[^a-z0-9]", "", re.sub(COMPANY_SUFFIXES, "", name.lower()))
    return key or raw


TRACKING_PARAMS = {
    "gh_src",
    "source",
    "src",
    "ref",
    "referrer",
    "referral",
    "lever-source",
    "lever-origin",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "trk",
    "trackingid",
    "refid",
}
IDENTIFYING_PARAMS = {
    "gh_jid",
    "opening",
    "openingid",
    "job",
    "jobid",
    "job_id",
    "jobreqid",
    "currentjobid",
    "posting",
    "postingid",
    "posting_id",
    "requisition",
    "requisitionid",
    "requisition_id",
    "reqid",
    "req_id",
    "vacancy",
    "vacancyid",
    "id",
}
LEGACY_ATTEMPT = "unknown"
# The note earlier workflows required before clicking submit ("submission awaiting
# confirmation"). Matched only against the latest note of a pending row, so handoff notes
# such as "Loom video submission required" don't count.
ATTEMPT_NOTE = re.compile(r"\bawaiting confirmation\b", re.IGNORECASE)
RELEASE_NOTE = "Reservation released, nothing sent"
RELEASE_STAGES = {"found", "pending", "skipped", "withdrawn"}


def _portal_key(host: str, path: str, query: list[tuple[str, str]]) -> str | None:
    """Canonical key for portals whose URL format is known: the path names the job."""
    parts = [p for p in path.split("/") if p]
    if host == "greenhouse.io" or host.endswith(".greenhouse.io"):
        params = {k.lower(): v for k, v in query}
        if "jobs" in parts:
            idx = parts.index("jobs")
            if idx >= 1 and idx + 1 < len(parts):
                return f"greenhouse.io/{parts[idx - 1]}/jobs/{parts[idx + 1]}"
        if parts[-2:] == ["embed", "job_app"] and params.get("for") and params.get("token"):
            return f"greenhouse.io/{params['for'].lower()}/jobs/{params['token']}"
        return None
    if host in {"jobs.lever.co", "jobs.eu.lever.co"} and len(parts) >= 2:
        return f"{host}/{parts[0]}/{parts[1]}"
    if host == "jobs.ashbyhq.com" and len(parts) >= 2:
        return f"{host}/{parts[0]}/{parts[1]}"
    return None


def url_key(url: str, strict: bool = False) -> str:
    """Comparable form of a posting URL.

    Known portals (Greenhouse boards and embeds, Lever, Ashby) key on the job id in the URL.
    Elsewhere the default key keeps only query parameters that name a job (``?opening=101``,
    ``?gh_jid=101``), so a link with ``?lang=en`` still matches: a false duplicate is safer
    than applying twice. A strict key keeps every non-tracking parameter, for reusing a
    reviewed CV only when the URL is the same.
    """
    if not url:
        return ""
    parsed = urlparse(url if "://" in url else f"https://{url}")
    host = parsed.netloc.lower().removeprefix("www.")
    path = re.sub(r"/(apply|application|applications/new)/?$", "", parsed.path.rstrip("/")).lower()
    query = parse_qsl(parsed.query, keep_blank_values=True)
    known = _portal_key(host, path, query)
    if known:
        return known
    if strict:
        kept = [
            (name.lower(), value)
            for name, value in query
            if name.lower() not in TRACKING_PARAMS and not name.lower().startswith("utm_")
        ]
    else:
        kept = [(name.lower(), value) for name, value in query if name.lower() in IDENTIFYING_PARAMS]
    return f"{host}{path}?{urlencode(sorted(kept))}" if kept else f"{host}{path}"


def unreconciled_attempt(row: dict) -> bool:
    """A row whose history may hide a submission made before attempts were tracked.

    `load` marks such rows with ``unknown`` and the next write keeps the mark, so moving the
    row to `skipped` or `found` afterwards does not hide it.
    """
    return row["submission_started"] == LEGACY_ATTEMPT


def _looks_attempted(row: dict) -> bool:
    note = last_note(row["notes"]).split(": ", 1)[-1]
    return (
        row["stage"] == "pending"
        and not row["submission_started"]
        and not row["applied_on"]
        and not note.startswith(RELEASE_NOTE)
        and bool(ATTEMPT_NOTE.search(note))
    )


def recorded_attempt(row: dict) -> bool:
    """A submission the tracker recorded with a date: never reserve the posting again."""
    return bool(row["applied_on"]) or row["submission_started"] not in {"", LEGACY_ATTEMPT}


LOCK_TIMEOUT = 120.0


@contextmanager
def _windows_lock(msvcrt, lock, timeout: float = LOCK_TIMEOUT, sleep=time.sleep):
    """Wait for the tracker lock on Windows.

    ``msvcrt.LK_LOCK`` gives up with OSError after about ten seconds, so poll the non-blocking
    form instead, report a timeout as a TrackerError and always unlock the region.
    """
    lock.seek(0)
    deadline = time.monotonic() + timeout
    while True:
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            break
        except OSError:
            if time.monotonic() >= deadline:
                raise TrackerError(
                    f"Another jobhunt session has held the tracker for over {timeout:.0f}s. Try again."
                ) from None
            sleep(0.1)
    try:
        yield
    finally:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


@dataclass
class Tracker:
    path: Path

    def load(self) -> list[dict]:
        if not self.path.exists():
            return []
        with self.path.open(newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            rows = [{f: row.get(f, "") or "" for f in FIELDS} for row in reader]
            legacy = "submission_started" not in (reader.fieldnames or [])
        for row in rows:
            # Older trackers kept attempts only in notes, and a version of this tool rewrote
            # them with an empty column. A pending row there may hide an unconfirmed send.
            if (legacy and row["stage"] == "pending" and not row["applied_on"]) or _looks_attempted(row):
                row["submission_started"] = LEGACY_ATTEMPT
        return rows

    @contextmanager
    def _lock(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.with_suffix(".lock").open("a+b") as lock:
            if os.name == "nt":
                import msvcrt

                with _windows_lock(msvcrt, lock):
                    yield
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(lock, fcntl.LOCK_UN)

    @contextmanager
    def _edit(self):
        with self._lock():
            rows = self.load()
            yield rows
            self.save(rows)

    def write_status(self, path: Path, stale_days: int = 21) -> tuple[str, int]:
        with self._lock():
            rows = self.load()
            text = render_status(rows, stale_days)
            tmp = path.with_suffix(".md.tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(path)
            return text, len(rows)

    def save(self, rows: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        tmp.replace(self.path)

    def find(self, query: str) -> list[dict]:
        rows = self.load()
        q = query.strip()
        qkey = company_key(q)
        ukey = url_key(q) if ("/" in q or "." in q) else ""

        def matches(row: dict) -> bool:
            if ukey and url_key(row["url"]) == ukey:
                return True
            if qkey and qkey in company_key(row["company"]):
                return True
            return q.lower() in row["role"].lower() or q.lower() == row["id"]

        return [row for row in rows if matches(row)]

    def get(self, row_id: str) -> dict:
        return self._row(self.load(), row_id)

    def add(
        self,
        company: str,
        role: str,
        url: str = "",
        stage: str = "applied",
        portal: str = "",
        salary_ask: str = "",
        cv: str = "",
        note: str = "",
        one_per_company: bool = True,
        force: bool = False,
        on: str | None = None,
    ) -> dict:
        check_stage(stage)
        with self._edit() as rows:
            when = on or today()
            if url:
                same_url = [r for r in rows if url_key(r["url"]) == url_key(url)]
                if same_url:
                    raise DuplicateError(
                        f"Already tracked: {same_url[0]['id']} ({same_url[0]['stage']}).", same_url[0]
                    )
            if one_per_company and not force:
                ck = company_key(company)
                same_co = [
                    r for r in rows if company_key(r["company"]) == ck and r["stage"] not in {"skipped"}
                ]
                if same_co:
                    r = same_co[0]
                    raise DuplicateError(
                        f"{company} already has {r['id']} ({r['stage']}). One role per company; pass --force to override.",
                        r,
                    )
            base = slugify(f"{company}-{role}")
            ids = {r["id"] for r in rows}
            row_id, n = base, 2
            while row_id in ids:
                row_id, n = f"{base}-{n}", n + 1
            row = {
                "id": row_id,
                "company": company,
                "role": role,
                "url": url,
                "portal": portal,
                "stage": stage,
                "applied_on": when if stage in {"applied", "interviewing", "offer"} else "",
                "salary_ask": salary_ask,
                "cv": cv,
                "notes": f"{when}: {note}" if note else "",
                "updated": when,
                "submission_started": "",
            }
            rows.append(row)
            return row

    def update(
        self,
        row_id: str,
        stage: str | None = None,
        note: str | None = None,
        on: str | None = None,
        if_stage: list[str] | None = None,
        **fields: str,
    ) -> dict:
        with self._edit() as rows:
            row = self._row(rows, row_id)
            if if_stage and row["stage"] not in if_stage:
                raise SubmissionBlocked(
                    f"{row_id}: stage is now {row['stage']!r}, not {' or '.join(if_stage)}. "
                    "Another session changed it. Read the row again before updating."
                )
            return self._update(row, stage, note, on, fields)

    @staticmethod
    def _row(rows: list[dict], row_id: str) -> dict:
        for row in rows:
            if row["id"] == row_id:
                return row
        raise TrackerError(f"No entry with id {row_id!r}.")

    @staticmethod
    def _update(row: dict, stage: str | None, note: str | None, on: str | None, fields: dict) -> dict:
        when = on or today()
        if stage:
            check_stage(stage)
            if stage in {"applied", "interviewing", "offer"} and not row["applied_on"]:
                row["applied_on"] = when
            row["stage"] = stage
        for key, value in fields.items():
            if (
                value is not None
                and key in FIELDS
                and key not in {"id", "notes", "updated", "submission_started"}
            ):
                row[key] = value
        if note:
            row["notes"] = f"{row['notes']} | {when}: {note}" if row["notes"] else f"{when}: {note}"
        row["updated"] = when
        return row

    def claim(self, row_id: str, *, reconciled: bool = False) -> dict:
        with self._edit() as rows:
            row = self._row(rows, row_id)
            if row["stage"] not in {"found", "pending"} or recorded_attempt(row):
                raise SubmissionBlocked(
                    f"{row_id}: already attempted or ineligible. Check the tracker before sending."
                )
            key = url_key(row["url"])
            same_posting = [r for r in rows if key and r is not row and url_key(r["url"]) == key]
            active = [r["id"] for r in same_posting if r["stage"] != "skipped" or recorded_attempt(r)]
            if active:
                raise SubmissionBlocked(
                    f"{row_id}: the same posting is also tracked as {', '.join(active)}. Check which row "
                    "holds its history, mark the other `skipped` with a note, then claim again."
                )
            unclear = [r["id"] for r in [row, *same_posting] if unreconciled_attempt(r)]
            if unclear and not reconciled:
                raise SubmissionBlocked(
                    f"{row_id}: {', '.join(unclear)} may record a submission made before attempts were "
                    "tracked. Check the notes, Sent folder and portal; confirm a verified receipt with "
                    "`track confirm --legacy-attempt`, or claim with `--reconciled` only if nothing was sent."
                )
            row["submission_started"] = today()
            return self._update(
                row, "pending", "Submission awaiting confirmation", row["submission_started"], {}
            )

    def release(self, row_id: str, reason: str, stage: str | None = None) -> dict:
        """Undo a claim, or clear an ``unknown`` attempt mark, after the user confirmed nothing was sent.

        Works at any stage short of a recorded application, so a claimed row that was later
        skipped or moved back to found does not block its posting for good.
        """
        if stage is not None:
            check_stage(stage)
            if stage not in RELEASE_STAGES:
                raise TrackerError(f"A released row goes back to {', '.join(sorted(RELEASE_STAGES))}.")
        with self._edit() as rows:
            row = self._row(rows, row_id)
            if row["applied_on"] or not (recorded_attempt(row) or unreconciled_attempt(row)):
                raise SubmissionBlocked(f"{row_id}: no open reservation to release.")
            row["submission_started"] = ""
            return self._update(row, stage, f"{RELEASE_NOTE}: {reason}", None, {})

    def confirm(
        self,
        row_id: str,
        note: str,
        on: str | None = None,
        *,
        legacy_attempt: bool = False,
        by_user: bool = False,
    ) -> dict:
        with self._edit() as rows:
            row = self._row(rows, row_id)
            if row["stage"] == "found":
                raise SubmissionBlocked(f"{row_id}: shortlisted with no pending submission to confirm.")
            if row["stage"] in {"skipped", "withdrawn"} or (
                row["stage"] == "rejected" and not row["applied_on"]
            ):
                raise SubmissionBlocked(
                    f"{row_id}: marked {row['stage']}, so a receipt contradicts the tracker. Check with the "
                    "user; if it was submitted, record it with `track set --stage applied`."
                )
            if row["stage"] == "pending" and not row["applied_on"]:
                started = row["submission_started"]
                if not recorded_attempt(row) and not (legacy_attempt or by_user):
                    raise SubmissionBlocked(
                        f"{row_id}: no recorded submission attempt. Check the posting and its history."
                    )
                if by_user and not recorded_attempt(row):
                    note = f"Submitted by the user. {note}"
                self._update(row, "applied", note, on, {})
                if days_since(started) is not None:
                    row["applied_on"] = started
            return row


def check_stage(stage: str) -> None:
    if stage not in STAGES:
        raise TrackerError(f"Unknown stage {stage!r}. Use one of: {', '.join(STAGES)}.")


def days_since(iso: str, ref: date | None = None) -> int | None:
    try:
        return ((ref or date.today()) - date.fromisoformat(iso)).days
    except ValueError:
        return None


def last_note(notes: str) -> str:
    return notes.split(" | ")[-1] if notes else ""


def _link(row: dict) -> str:
    label = f"{row['company']}, {row['role']}"
    return f"[{label}]({row['url']})" if row["url"] else label


def _table(rows: list[dict], cols: list[tuple[str, callable]]) -> list[str]:
    head = "| " + " | ".join(c for c, _ in cols) + " |"
    sep = "|" + "---|" * len(cols)
    body = ["| " + " | ".join(str(fn(r)).replace("|", "/") for _, fn in cols) + " |" for r in rows]
    return [head, sep, *body]


def render_status(rows: list[dict], stale_days: int = 21, ref: date | None = None) -> str:
    by_stage: dict[str, list[dict]] = {s: [] for s in STAGES}
    for row in rows:
        by_stage.setdefault(row["stage"], []).append(row)
    for group in by_stage.values():
        group.sort(key=lambda r: r["updated"], reverse=True)

    applied = by_stage["applied"]
    stale = [r for r in applied if (days_since(r["updated"], ref) or 0) >= stale_days]
    counts = ", ".join(f"{s} {len(by_stage[s])}" for s in STAGES if by_stage[s])
    out = [
        "# Job hunt status",
        "",
        f"Updated {(ref or date.today()).isoformat()}. {len(rows)} tracked: {counts or 'nothing yet'}.",
        "",
        "Generated by `jobhunt status` from tracker.csv. Edit the tracker, not this file.",
    ]

    sections = [
        ("Offers", by_stage["offer"]),
        ("Interviewing", by_stage["interviewing"]),
        ("Needs you", by_stage["pending"]),
    ]
    for title, group in sections:
        if group:
            out += ["", f"## {title} ({len(group)})", ""]
            out += _table(
                group,
                [
                    ("Role", _link),
                    ("Latest", lambda r: last_note(r["notes"])),
                    ("Updated", lambda r: r["updated"]),
                ],
            )

    if applied:
        out += ["", f"## Applied, waiting ({len(applied)})", ""]
        if stale:
            out += [
                f"{len(stale)} without news for {stale_days}+ days. Consider a follow-up or closing them.",
                "",
            ]
        out += _table(
            applied,
            [
                ("Role", _link),
                ("Applied", lambda r: r["applied_on"]),
                ("Portal", lambda r: r["portal"]),
                ("Ask", lambda r: r["salary_ask"]),
            ],
        )

    if by_stage["found"]:
        out += ["", f"## Found, not applied ({len(by_stage['found'])})", ""]
        out += _table(by_stage["found"], [("Role", _link), ("Notes", lambda r: last_note(r["notes"]))])

    closed = by_stage["rejected"] + by_stage["withdrawn"]
    if closed:
        out += ["", f"## Closed ({len(closed)})", ""]
        out.append(", ".join(f"{r['company']} ({r['stage']}, {r['updated']})" for r in closed) + ".")

    if by_stage["skipped"]:
        out += ["", f"## Skipped ({len(by_stage['skipped'])})", ""]
        out += [
            f"- {r['company']}, {r['role']}: {last_note(r['notes']) or 'no reason logged'}"
            for r in by_stage["skipped"]
        ]

    return "\n".join(out) + "\n"
