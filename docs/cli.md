# CLI reference

`jobhunt [--home DIR] <command> ...`. The workspace defaults to `./me`, or `$JOBHUNT_HOME`. Every command has `-h`.

Exit codes: `0` ok · `1` error · `2` bad usage · `3` needs review · `4` blocked.

## Setup

| Command | Does |
|---|---|
| `jobhunt init [--force]` | Creates the workspace from the example persona. |
| `jobhunt doctor` | Checks Python, browser, workspace, config validity, base CV, and whether you replaced the example persona. |

## Postings

```bash
jobhunt fetch https://jobs.ashbyhq.com/acme/1234             # markdown to stdout
jobhunt fetch <url> --save me/postings/acme-senior.md        # keep a snapshot
jobhunt fetch <url> --json                                   # structured
```

Uses the public posting APIs of Ashby, Lever and Greenhouse; other URLs are fetched as plain HTML (pages that need JavaScript will tell you to use a browser).

```bash
jobhunt screen <url|file|->            # verdict + snippets, exit 0/3/4
jobhunt screen post.md --warn kafka    # extra terms for this run
jobhunt screen post.md --json
```

Terms come from `[screen]` in `profile.toml`. Matching is case-insensitive; spaces and hyphens are interchangeable; a trailing `*` matches stems. A reject term preceded by a negation ("no on-call") is downgraded to review so you can confirm it.

## CVs

```bash
jobhunt cv new acme-senior --base fullstack --company Acme --role "Senior Engineer" --url <url>
jobhunt cv build acme-senior            # HTML + PDF in me/cvs/, fails if over the page limit
jobhunt cv build                        # all targets
jobhunt cv build --html-only            # no browser needed
jobhunt cv list
jobhunt cv css                          # copy the stylesheet to me/cv.css to customize
```

Pass `--reuse` to `cv new` with the posting URL to keep an existing target for the same vacancy. The URL must match the saved one (see URL matching below), and any `--company` or `--role` given must match the target. A different posting needs a different slug.

A target file sets `base` and may override `headline`, `summary`, `skills` (table) and `experience` (table of experience id → list of bullet keys, in order). Unknown ids or keys fail with the list of valid ones.

## Salary

```bash
jobhunt ask --posted "90k-160k" --period year     # midpoint by default
jobhunt ask --track frontend --period hour        # no posted range: your target, converted
jobhunt ask --currency EUR                        # uses [salary.other.EUR]
```

Exit 3 when the ask is below your target. Periods convert with 160 hours or 20 days per month.

## Writing

```bash
jobhunt lint note.txt --kind linkedin_note        # limit from [writing.limits]
pbpaste | jobhunt lint - --max 300
```

Flags banned characters (with line:col), banned phrases (whole words, any case) and length.

## Tracker

```bash
jobhunt track find acme                           # run before every application
jobhunt track add --company Acme --role "Senior Engineer" --url <url> --stage found
jobhunt track claim acme-senior-engineer            # immediately before the authorized send
jobhunt track confirm acme-senior-engineer          # after verifying the receipt
jobhunt track release acme-senior-engineer --note "login wall, nothing sent"
jobhunt track add --company Hooli --role Staff --stage pending --note "needs a Loom video"
jobhunt track set acme-senior-engineer --stage interviewing --note "Tech interview Thu 14:00"
jobhunt track list --stage applied --stage pending
jobhunt status [--print] [--stale-days 21]
```

For a new application, create the row with `--stage found`. Immediately before an authorized submission, run `jobhunt track claim <id>`. Exit 0 reserves one attempt for this session. Exit 4 means stop. Concurrent commands on the same local tracker serialize their writes. The submission date in `submission_started` stays on the row across restarts.

After verifying the receipt or success screen, run `jobhunt track confirm <id> [--date YYYY-MM-DD]`. It refreshes STATUS.md and preserves later stages. It refuses a `skipped` or `withdrawn` row (exit 4): a receipt there contradicts the tracker, so check with the user first. Older tracker files are read automatically. A pending row with no recorded attempt gets `submission_started = unknown` when the tracker has no such column, or when its latest note says the submission is "awaiting confirmation" (the note earlier workflows wrote before clicking submit). The mark is saved on the next write, so moving the row to `skipped` or `found` does not clear it. `claim` refuses those rows and `confirm` needs `--legacy-attempt`. `claim` also stops while another row tracks the same posting, unless that row is `skipped` with no dated attempt, and an `unknown` mark on any row of the posting blocks it too. `--reconciled` covers only these note-based or `unknown` attempts, never a dated one. Use `--legacy-attempt` only for a verified receipt whose pending attempt was recorded in old notes. Use `claim --reconciled` only after checking that nothing was sent. If a reserved attempt has an uncertain outcome, verify it with the user before taking further action. When the user confirms nothing was sent (login wall, they backed out), `jobhunt track release <id> --note "<why>" [--stage found|pending|skipped|withdrawn]` clears the reservation so the posting can be claimed again. It works at any stage short of a recorded application (a claimed row later marked `skipped` included), also clears an `unknown` mark, and keeps the current stage unless `--stage` is given. For a pending handoff the user submitted themselves (login, video), record the receipt with `track confirm <id> --by-user`.

Stages: `found`, `pending` (waiting on you), `applied`, `interviewing`, `offer`, `rejected`, `skipped`, `withdrawn`.

`set --if-stage <stage>` (repeatable) updates only if the row is still at a stage you read; otherwise it exits 4 and changes nothing. Use it when a session may be stale, so it cannot move a confirmed application back to `pending`.

URL matching: Greenhouse board and embed links, Lever and Ashby URLs compare by the job id in the URL. Other URLs compare by host and path plus the query parameters that name a job (`gh_jid`, `opening`, `jobId`, `currentJobId`, `requisitionId`, `id`...). So `?opening=100` and `?opening=101` are different postings, while `?lang=en` or `?alternateChannel=search` don't hide a duplicate. `cv new --reuse` is stricter: it keeps every parameter except tracking ones (`utm_*`, `gh_src`, `source`, `ref`...).

`add` refuses a URL that's already tracked, even with `--force`, and, when `one_per_company = true`, a second active role at the same company (`--force` overrides). Notes are appended with dates, so the `notes` column is the history of each application.
