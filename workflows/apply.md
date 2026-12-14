# Workflow: apply

**Goal:** submit a tailored, truthful application, or hand it to the user with everything prepared.

**Input:** one or more posting URLs (pasted by the user or shortlisted by `hunt`).

**Done when:** each posting is recorded as `applied` (submission confirmed), `pending` (exact blocker and link), or `skipped` (rule and evidence), and the user got a short report.

## Steps

For each posting, in order:

1. **Duplicate check.** `jobhunt track find <url>` and `jobhunt track find <company>`. Keep the tracker ID for the exact posting, including a shortlisted or pending row. Read `jobhunt track find <url> --json` for its stage, application date, submission attempt and notes, and remember the stage you read: later updates from this session pass it as `--if-stage`. Your own commands change it: after `track claim` the expected stage is `pending`, and after `track release` or `track set` it is the stage that command reported. If it was already submitted, report the date and stop. For an attempt awaiting confirmation, check the success screen, confirmation email or Sent folder as appropriate. On matching confirmation, run `jobhunt track confirm <id>` and stop. If an older tracker recorded the attempt only in notes, verify the notes and receipt for this exact posting and use `--legacy-attempt`. If `track claim` reports a possible earlier submission (older trackers), do not retry it until the notes, Sent folder and portal show nothing was sent, then `track claim <id> --reconciled`. If still unclear, leave it pending for the user and stop. If another role at the same company is active and `one_per_company` is on, ask before continuing.

2. **Read it.** `jobhunt fetch <url> --save me/postings/<slug>.md` (skip if `hunt` already saved it) or open it. Run `jobhunt screen`. Re-check every hard rule against the full text. If it fails one, log `skipped` with the evidence and move on.

3. **Tailor the CV.**
   - Use the saved slug for this posting when resuming. Run `jobhunt cv new <slug> --reuse --base <closest base> --company ... --role ... --url <posting-url>`. If the slug belongs to another posting, use a distinct slug. Check the saved company and role before reusing a target. For older targets with no URL, verify the posting with the user before associating it.
   - For a reviewed target, keep its edits and proceed to the build. For a new target, tailor it as follows.
   - In the target file, write a `headline` and 2-3 sentence `summary` aimed at this posting: name the 2-3 things they ask for that the user has actually done, using facts from `cv.toml` only.
   - Reorder `experience` bullets so the most relevant come first. Add skills only if they're in `cv.toml` or the base.
   - `jobhunt cv build <slug>`. Must be within the page limit. Open the HTML or PDF and read it once.

4. **Prepare answers.**
   - Salary: `jobhunt ask --posted "<range from posting>" --period <period of the form field> [--currency X]`. If it exits 3 (below target), ask the user before applying.
   - Free-text questions: draft from `cv.toml` facts, run `jobhunt lint - --kind form_answer`, keep it short. If a question needs a story or opinion you don't have, leave it to the user.
   - Note every inferred answer (start date, years with X, "are you comfortable with Y").

5. **Check authorization before filling.** Read `docs/portals.md`. Identify the employer, posting and portal destination. Use the user's existing explicit authorization if it covers this posting, destination and action. If the destination changes or permission is unclear, ask before entering personal data or selecting the PDF. For a preparation-only request, stop with the local PDF and answers and record the handoff as `pending`. Treat a missing browser the same way. Once authorized, fill the approved form and attach the tailored PDF. Use only `profile.toml` contact data. Follow the hard safety rules in `AGENTS.md`: anything requiring login, an ID, a video, a test or a personal story goes to `pending`.

6. **Submit once.** Check the user authorized submission. Use the exact tracker ID from step 1. For a new posting, add it as `found` first using step 7. Immediately before clicking, run `jobhunt track claim <id>`. Only the session receiving exit 0 may submit. On any other result, stop and check the existing attempt. If it names another row for the same posting, keep the row with the history and mark the other `skipped` with a note before claiming again. A prior claim survives an interruption. Hand an unresolved attempt to the user. If the claim succeeded but nothing was sent (login wall, form error before submit, the user backed out), and the user confirms that, run `jobhunt track release <id> --note "<why>"` and record the handoff. Click once and look for the success screen or confirmation email. If the outcome is unclear, keep the row pending and hand the user the link to verify.

7. **Record each outcome as it happens.**
   - For an existing posting, use `jobhunt track set <id> --stage <stage> --note "<reason or confirmation>" --if-stage <expected stage>`, where the expected stage is the one read in step 1 or left by this session's last tracker command. Exit 4 means another session moved the row: read it again and do not overwrite it. For a new posting, use `jobhunt track add --company "<company>" --role "<role>" --url "<url>" --stage <stage> --note "<reason>"` and keep the returned ID for subsequent updates. If the add reports a duplicate, resolve the match and its stage before proceeding.
   - On confirmation, run `jobhunt track confirm <id> --note "<confirmation>"`. Record submission details on the same row with `jobhunt track set <id>` and `--portal`, `--cv`, `--ask` and `--note` as applicable. If the tracker update fails after submission, retry only the local update.
   - For a handoff, record the blocker, link and prepared materials as `pending`. For a hard-rule rejection, record the evidence as `skipped`. Append the outcome to the current `me/log/` file.

8. **Report** with the format in `AGENTS.md`, then `jobhunt status`.

## Applying by email

Prepare the email and CV locally. Verify the recipient with the user, lint the draft and follow the message approval rules in `AGENTS.md` before creating a draft or attaching a file in the mail service. Once approved, find the exact row or add it as `found`, then run `jobhunt track claim <id>`. Send once only on exit 0. Verify it in Sent, run `jobhunt track confirm <id>`, and record `--portal email` on that ID.
