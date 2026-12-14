# Using other agents

Claude Code is the default and the most tested. Each agent uses the same instructions and tools:

- **Instructions:** `AGENTS.md` (+ the file in `workflows/` the request calls for).
- **Tools the agent must have:** a shell (for `jobhunt`), file read/write, web search/fetch. For applying: a browser it can drive. For the inbox: email access.

| Agent | Instructions | Browser | Notes |
|---|---|---|---|
| Claude Code | `CLAUDE.md` imports `AGENTS.md`; slash commands in `.claude/commands/` | Claude in Chrome (`/chrome`) | Subagents make `/hunt` fast. |
| OpenAI Codex CLI | Reads `AGENTS.md` natively | Playwright MCP | [Seven repository skills](#openai-codex-cli) for setup through status. |
| Gemini CLI | Add `{"context": {"fileName": ["AGENTS.md", "GEMINI.md"]}}` to `.gemini/settings.json` | Playwright MCP | |
| Cursor | Reads `AGENTS.md`; or add a rule that points to it | Playwright MCP or the built-in browser | |
| Aider | `aider --read AGENTS.md --read workflows/apply.md` | none built in | Good for `setup` and drafting; apply by hand. |
| GitHub Copilot (agent mode) | Reads `AGENTS.md` | Playwright MCP | |

Tool support changes quickly; check your agent's docs if a file isn't picked up. A one-line fallback that works everywhere: start the session with "Read AGENTS.md and follow it."

## OpenAI Codex CLI

[Install Codex CLI](https://developers.openai.com/codex/cli/) and complete the [workspace setup](getting-started.md#3-create-your-workspace). Start `codex` from the repository root. In the Codex prompt, open `/skills` and look for the following repository skills. Include the skill name in your prompt with any URLs, company names or criteria it needs.

| Example prompt in Codex | Result |
|---|---|
| `$jobhunt-setup` | Build your profile and first CV |
| `$jobhunt-hunt 10 remote frontend roles` | Screen and shortlist postings |
| `$jobhunt-apply <posting URL>` | Tailor an application and track submission or handoff |
| `$jobhunt-inbox` | Match recruiting emails to tracker entries |
| `$jobhunt-prep Acme technical interview` | Prepare a brief for that interview |
| `$jobhunt-outreach find three freelance prospects` | Draft messages for approval |
| `$jobhunt-status` | Refresh the dashboard and flag items needing attention |

For a local smoke test, enter `$jobhunt-status` after `jobhunt init`. Check that Codex reports the tracker counts and writes `me/STATUS.md`. Skills live in `.agents/skills/` and use the repository's shared instructions. [Codex skills guide](https://developers.openai.com/codex/skills/)

For live searches, give Codex access to web search and allow the CLI to fetch the selected public postings. For browser-driven applications, install Node.js with `npx` and Google Chrome in the environment that runs Codex. Register Playwright from your terminal:

```bash
codex mcp add playwright -- npx -y @playwright/mcp@latest --isolated
codex mcp list
```

If you already have a Chromium binary, you can register it explicitly. For a machine without a display, use:

```bash
codex mcp add playwright -- npx -y @playwright/mcp@latest --isolated --headless --executable-path "/absolute/path/to/chromium"
```

Start a new Codex session, check `/mcp`, then ask Codex to open `about:blank` with Playwright. Verify the browser reports that page URL. If launch fails, check the executable path and whether the session needs `--headless`. The isolated browser starts with a fresh profile.

If browser tools are unavailable, Codex can prepare the application and log the URL and remaining manual step as pending. For inbox review, connect an email tool with search and read access, or paste the relevant threads. Sending requires a send-capable tool and approval for the individual message. [Codex MCP guide](https://developers.openai.com/codex/mcp/)

## Browser automation without Claude in Chrome

[Playwright MCP](https://github.com/microsoft/playwright-mcp) gives any MCP-capable agent a real browser:

```json
{
  "mcpServers": {
    "playwright": { "command": "npx", "args": ["@playwright/mcp@latest"] }
  }
}
```

Use a dedicated browser profile, stay logged out of sites you don't want the agent touching, and keep the safety rules in `AGENTS.md` (no CAPTCHAs, no passwords, no IDs).

## Email

Any email MCP server works if it can search, read, and (optionally) send. Without one, run `inbox` by pasting the relevant emails into the chat; the agent still updates the tracker.

## Model choice

The workflows are written to be followed by mid-size models, but tailoring and form-filling are judgment-heavy. Use the strongest model you can for `apply`, `prep` and `outreach`; a cheaper one is fine for `inbox` and `status`.
