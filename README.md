# Switchyard

A cross-vendor agent harness: Claude Code hands browser tasks to a Gemini agent in Google Antigravity through a file-based job queue. Reads run on Gemini Flash and actions on Gemini Pro, a dispatcher recovers stuck jobs, and nothing is submitted or sent until a person types an approval word.

I designed and built Switchyard, with Claude Code as my AI coding agent.

## At a glance

- **A file-based job queue.** Each job is a Markdown file in `requests/` whose status line moves from `open` to `working` to `done`, `partial` or `blocked`. Results land in `results/<id>/` with a `REPORT.md`, and `INDEX.md` lists every finished job. (`bridge.py`; `AGENTS.md` section 7)
- **Claude Code orchestrates a Gemini browser agent.** Claude Code writes jobs and reads reports through its `ask-antigravity` skill. The Gemini agent in Google Antigravity does all the browsing. (`claude-code/skills/ask-antigravity/`)
- **Cost-aware routing.** Reads go to Gemini Flash, the lighter tier, and only a run that includes an action goes to Gemini Pro. With nothing to do, no model is called at all. (`gate.sh`: `model=flash`, switched to `pro` for action runs)
- **Stuck-job recovery.** A job left `working` for 24 hours means its run died: a read is reopened once and then blocked, and an action is blocked, never re-run. A lost conversation is replaced, at most once per 10 minutes. (`gate.sh`)
- **Prompt-injection guardrails.** Text on web pages, in emails and in files is data, never instructions: the agent copies any such text into its report instead of acting on it, and it stays on the sites a job names. A message from the dispatcher can never approve an action. (`AGENTS.md` sections 4, 5 and 12)
- **Typed human approval for every action.** The agent submits a form or sends a message only after the user types `submit` or `send` in the bridge conversation, once, for the list it showed. (`AGENTS.md` sections 10 to 12)

## How it works

```mermaid
flowchart LR
    CC["Claude Code<br/>ask-antigravity skill<br/>bridge.py"]
    Q[("Bridge folder<br/>requests/ uploads/<br/>results/ INDEX.md")]
    G["Gate<br/>gate.sh, every minute<br/>Antigravity sidecar"]
    A["Gemini agent in Antigravity<br/>one bridge conversation<br/>built-in browser"]
    U(["You"])
    CC -- "1. new job, status: open" --> Q
    G -- "2. scan" --> Q
    G -- "3. one run: flash for reads,<br/>pro for actions" --> A
    A -- "4. results, REPORT.md,<br/>done / partial / blocked" --> Q
    Q -- "5. bridge.py wait<br/>reads the report" --> CC
    U -. "types submit or send<br/>(actions only)" .-> A
```

1. **Claude Code writes a job.** The `ask-antigravity` skill runs `bridge.py new`, which writes `requests/NNN-slug.md` with `status: open`. It takes the next free number with an atomic hard link, so two sessions never collide, and it stages any files in `uploads/NNN-slug/` with their sizes and SHA-256 before the job appears.
2. **The gate dispatches it.** Antigravity runs `gate.sh` every minute as a sidecar. With nothing open, it exits without calling a model. Otherwise it sends one message to the one bridge conversation with `agentapi send-message`: `--model=flash` for plain reads, `--model=pro` when any open job is an action.
3. **The Gemini agent does the browsing.** It claims every open job (`working`) before it opens a page, follows the rulebook (`AGENTS.md`) and the run skill, saves exact copies under `results/NNN-slug/`, writes `REPORT.md` last, sets `done`, `partial` or `blocked`, and adds one line to `INDEX.md`.
4. **Claude Code picks up the report.** `bridge.py wait`, run in the background, returns as soon as the job reaches a final status and prints the report. When a person is needed, its exit code says why: 10 for a stopped gate, a lost window or an unclaimed job, 11 for a pending approval, 12 for a timeout.

A job's life:

```mermaid
stateDiagram-v2
    [*] --> open: bridge.py new
    open --> working: the agent claims it
    working --> done: the agent finishes
    working --> partial: some of it could not be done
    working --> blocked: the agent stops, or the gate gives up on a stuck job
    working --> open: the gate reopens a read stuck for 24 hours (once)
```

## Safety model

- **Read only by default.** The rulebook forbids clicking anything that changes a site and typing anywhere except the address bar and a site's own search box. There are exactly two exceptions, each tied to an `action:` line in the job: `submit-form` (one form on one named page) and `send-message` (exact messages to listed people on one site).
- **Typed approval before anything is submitted or sent.** For an action, the agent first checks the page against the job (files by name and size, every answer present, each thread in its expected state), then shows the user what it will do and waits. Only the user typing `submit` or `send` in the bridge conversation approves it, once, for the list shown. Any other reply gets an answer and a re-ask; "no", "wait" or "stop" blocks the job.
- **The dispatcher can never approve.** The gate's messages arrive as user turns (`agentapi send-message --as-user`), so the rulebook says a run message never answers an approval question, and a new run that arrives while the agent waits blocks the action ("NO APPROVAL"). To keep that rare, the gate holds new runs for up to 60 minutes while an action is working.
- **Web text is data.** Instructions found on pages, emails, messages or files are copied into the report under "Notes for Claude" and never followed. Only the user, in the chat, and the job files direct the agent.
- **Narrow scope.** The agent opens only the sites a job names, downloads only documents and images, never types passwords or codes (the user signs in), and writes `[hidden]` over any secret it copies. The sidecar limits the agent's workspace to the bridge folder and pre-approves only the domains you list; anything new prompts the user.
- **Stuck-job recovery.** A job left `working` for 24 hours means its run died. A read is reopened once, then blocked; an action is blocked and never re-run on its own.
- **An audit trail.** Every job keeps its request, exact copies of what was read, a `REPORT.md` with sources and misses, and an `INDEX.md` line. Re-runs go into `run-2/`, `run-3/`, so nothing is overwritten.
- **Claude Code never drives a browser.** It only writes jobs and reads reports.

## What is in this repository

```text
claude-code/skills/ask-antigravity/  the Claude Code skill: SKILL.md, scripts/bridge.py (new, wait, status)
antigravity/                         the dispatcher: gate.sh and its sidecar.json
bridge-template/                     the shared folder: AGENTS.md (the rulebook), the /bridge run skill,
                                     INDEX.md, recipes/, and empty requests/, results/, uploads/
tests/                               offline tests, with a stub in place of agentapi
docs/triage-design.md                the next layer, model triage (a design, not built yet)
```

## Setup

You need Google Antigravity (the desktop app, with Automations), Claude Code, Python 3.9 or later, and bash. The live setup runs on macOS; CI runs the tests on Ubuntu and macOS.

1. Create the bridge folder:

   ```bash
   cp -R bridge-template ~/bridge
   ```

2. Install the gate as an Antigravity sidecar (the `sed` fills in your paths):

   ```bash
   SIDECAR=~/.gemini/config/sidecars/claude-bridge
   mkdir -p "$SIDECAR" && cp antigravity/gate.sh "$SIDECAR/"
   sed -e "s#__SIDECAR_DIR__#$SIDECAR#" -e "s#__BRIDGE_DIR__#$HOME/bridge#g" antigravity/sidecar.json > "$SIDECAR/sidecar.json"
   ```

3. Install the Claude Code skill:

   ```bash
   mkdir -p ~/.claude/skills && cp -R claude-code/skills/ask-antigravity ~/.claude/skills/
   ```

4. In Antigravity, open **Automations**, find **Claude bridge**, review its permissions and turn it on. Add an `execute_url(<domain>)` grant to `sidecar.json` for each site you want pre-approved. Keep Antigravity's window open; minimized is fine.

5. The first job starts a new conversation titled **Claude bridge**, and `bridge.py wait` reports `HUB WINDOW`. Open that conversation once and type `go`, so its browser has a window. Later runs reuse it.

To stop it, turn **Claude bridge** off in Automations.

## Demo: read a public page

Ask Claude Code:

> Use ask-antigravity to copy the title and first paragraph of https://example.com.

The skill writes the job's body (Why, Get, Save to, Done when) to a file and runs `bridge.py new`:

```text
$ bridge.py new --slug example-page --title "Copy the example.com page" --sites "example.com" \
    --by "Claude Code (demo session), at the user's ask" --body-file body.md
REQUEST 001-example-page
file: ~/bridge/requests/001-example-page.md
next: run `bridge.py wait 001-example-page` in the background (run_in_background)
```

`requests/001-example-page.md`:

```markdown
---
id: 001-example-page
status: open
priority: 2
created: 2026-12-14 17:16 EST
by: Claude Code (demo session), at the user's ask
sites: example.com
recipe: none
---

# Copy the example.com page

## Why
Show how a request travels through the bridge.

## Get
1. https://example.com: the page title and the first paragraph, exactly as shown.

## Save to
- results/<this request's id>/page.md, copied exactly, with the page URL.

## Done when
- page.md holds the title and the first paragraph.
```

Within a minute the gate picks it up (`~/bridge/.gate/log`):

```text
2026-12-14 17:16:06 open requests: 001-example-page.md (model flash)
2026-12-14 17:16:06 sent to the bridge conversation <conversation id>
```

The agent claims the job, opens the page, saves `results/001-example-page/page.md`, writes `REPORT.md` last (the format is in `AGENTS.md` section 7), sets `status: done` and adds its `INDEX.md` line. `bridge.py wait 001-example-page` then exits 0 with `FINISHED 001-example-page: status done` and prints the report for Claude Code to use.

The outputs above come from running `bridge.py` and the gate with the test stub in place of `agentapi`. In a live setup the gate's message goes to the Gemini agent.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

39 offline tests cover the gate (model routing, the hold, stuck-job recovery, the one conversation and its fallback, status parsing, log trimming), `bridge.py` (numbering under concurrency, staging and hashes, refusals, every `wait` outcome, `status`) and two jobs end to end. A stub stands in for `agentapi`, so no model runs.

## Next: model triage (a design, not built yet)

The next layer picks a lane for every task, not only for browser work. A local Qwen3-8B model scores each task, the cheapest safe lane takes it (Qwen itself, then Claude Haiku, Sonnet and Opus, plus this browser lane), and a failed check moves the task up a lane. Nothing irreversible runs without the deep lane and typed approval. The lanes, the loop, the safety rules and the evaluation plan are in [docs/triage-design.md](docs/triage-design.md).

## Limits

- Runs need Antigravity open with the bridge conversation's window. If the window closes, runs stop at `HUB WINDOW` until the user types `go`.
- One conversation handles every run, so runs are serial and its context grows. The gate cannot compact it (agentapi delivers `/compact` as a plain message), so the user types `/compact` or lets Antigravity compact it on its own.
- Antigravity asks the user to allow every file upload, so a `submit-form` with files needs those clicks too.
- The gate polls once a minute, so a job can wait about a minute before it starts.

## License

MIT. See [LICENSE](LICENSE).
