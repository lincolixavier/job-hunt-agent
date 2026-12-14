# Changelog

All notable changes are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Seven Codex CLI skills for the job-search workflows and tracker dashboard, with setup and browser integration instructions.

### Fixed

- Concurrent sessions reserve a single attempt per posting. Matching receipts update a pending submission and refresh the dashboard.
- Tracker URL matching keys known portals (Greenhouse boards and embeds, Lever, Ashby) on the job id and keeps job-identifying query parameters elsewhere, so `?opening=100` and `?opening=101` are distinct postings while `?lang=en` still matches. CV preparation can resume a reviewed target only for the same posting URL, company and role.
- Pending rows from trackers that predate attempt tracking, including ones already migrated with an empty `submission_started`, need reconciling before `track claim`. `track claim` also stops while another row tracks the same posting, and a possible submission recorded on any row of the posting blocks it whatever that row's stage. `track release` undoes a claim when nothing was sent, at any stage short of a recorded application, and `track confirm --by-user` records a handoff the user submitted. `track confirm` refuses a receipt for a `skipped` or `withdrawn` row instead of reporting success. `track set --if-stage` keeps a stale session from overwriting a newer stage. On Windows, the tracker lock waits up to two minutes for another session instead of failing after about ten seconds, and a timeout is reported as an error instead of a traceback.
- Application workflows now update the shortlisted tracker row and check authorization before sending data to a portal.
- Outreach approval covers the full message and its attachments, including revisions.

## [0.1.0] - 2026-11-19

### Added

- `AGENTS.md` with principles, safety rules, untrusted-content handling and reporting format; `CLAUDE.md` importing it.
- Workflows: `setup`, `hunt`, `apply`, `inbox`, `prep`, `outreach`, with matching Claude Code slash commands.
- `jobhunt` CLI (standard library only):
  - `init`, `doctor`
  - `fetch` for Ashby, Lever and Greenhouse public APIs, with a plain-HTML fallback
  - `screen` with stems, hyphen/space-insensitive matching and negation awareness
  - `cv new/build/list/css` with one-page enforcement
  - `ask` for salary policy (midpoint, max, target) across periods and currencies
  - `lint` for banned characters, phrases and length limits
  - `track add/set/find/list` with duplicate and one-per-company protection
  - `status` generating a Markdown dashboard with stale applications flagged
- Example workspace with a fictional persona.
- Docs: getting started, how it works, CLI reference, other agents, portal field notes, sources, writing guide, responsible use, FAQ.
- CI (ruff + pytest on Linux and macOS, Python 3.11 to 3.13), Dependabot, issue and PR templates.

[Unreleased]: https://github.com/lincolixavier/job-hunt-agent/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/lincolixavier/job-hunt-agent/releases/tag/v0.1.0
