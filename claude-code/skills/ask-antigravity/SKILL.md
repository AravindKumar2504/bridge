---
name: ask-antigravity
description: Get web pages or browser context that Claude Code cannot reach (pages behind the user's sign-ins, or pages that fetch tools cannot read) through the Antigravity bridge, and run the actions the user approves there (submitting one form, sending messages). Writes the request in the exact format, stages files, and waits for the Antigravity agent's report. Use it instead of asking the user to paste a page.
allowed-tools: Bash("${CLAUDE_SKILL_DIR}/scripts/bridge.py" *)
---

# Ask Antigravity (the browser bridge)

Antigravity has a browser, signed in as the user. The bridge folder (`~/bridge` unless `BRIDGE_DIR` says otherwise) is where Claude Code and the Antigravity agent meet. Claude Code writes `requests/<id>.md`. Within about a minute a gate in Antigravity sends it to one bridge conversation. The agent saves the results in `results/<id>/` and writes `REPORT.md` last. Its rules are in the folder's `AGENTS.md`.

The script is `"${CLAUDE_SKILL_DIR}/scripts/bridge.py"`. Always use it to write requests. The gate sends only requests with an exact `status: open` line, and the script also gets numbering, times, file sizes and hashes right.

## Every run uses the user's Antigravity quota, so ask narrowly

- Look in `results/` and `INDEX.md` first, since the answer may already be saved.
- Make one request per need. Put related pages from the same site in one request instead of several.
- Name the exact pages (URLs) and the exact fields to copy. Prefer JSON or plain-text pages, such as the ones a recipe in `recipes/` names.
- Cap lists ("the 20 newest", "posted in the last 7 days") and say what to skip.
- Never ask for screenshots unless a picture is the point.

## A read request (most requests)

1. Write the body to a file, in this shape:

   ```
   ## Why
   One line: what Claude Code will do with it.

   ## Get
   1. <URL>: exactly what to copy.

   ## Save to
   - results/<this request's id>/<name>.md, copied exactly, with the page URL.

   ## Done when
   - The check that shows it is complete.
   ```

2. Create the request:
   `"${CLAUDE_SKILL_DIR}/scripts/bridge.py" new --slug <short-name> --title "<title>" --sites "<site>" --by "Claude Code (<this session's topic>), at the user's ask" --body-file <file>`
   Add `--recipe recipes/<site>.md` if the site has a recipe. Add `--priority 1` if it should run before other waiting requests.
3. Wait in the background. Run `"${CLAUDE_SKILL_DIR}/scripts/bridge.py" wait <id>` with Bash `run_in_background: true`. The session wakes when it exits, and other work can go on meanwhile.
4. Read the REPORT.md that it prints, then the saved files. Downloaded files stay in `~/Downloads` under the names listed in "Captured". Move them into `results/<id>/files/`.

## Actions (only when the user asked for that action, in their own words)

- **Submit one form:**
  `bridge.py new --action submit-form --slug <name> --title "<title>" --sites "<site>" --by "..." --url <page with the form> --files <file> [<file> ...] [--answers-file <answers.md>] [--resubmit]`
  - The script stages the files in `uploads/<id>/`, lists their sizes and SHA-256, and writes the standard steps (AGENTS.md section 10).
  - `answers.md` holds every field's answer, word for word. The agent never guesses an answer.
- **Send messages:** `bridge.py new --action send-message ...` with a body that lists each person, the exact message, and an `expect:` line (`empty` or `one-from-user`), as AGENTS.md section 11 requires.
- **The approval word:**
  - The agent asks the user to type `submit` or `send` in the bridge conversation before it changes anything.
  - About 2 minutes after the agent starts the request, `wait` exits with APPROVAL. Tell the user to open Antigravity, check what it shows, and type the word only if it is right.
  - Then run `wait <id> --no-approval-notice` in the background.
  - While an action waits for the word, the gate holds every other request (up to 60 minutes).

## What wait's exit code means

- **0 FINISHED:** read the report. Its status is done, partial or blocked. For blocked, its "Notes for Claude" say why.
- **10 NOT STARTED, HUB WINDOW or NOT CLAIMED:** tell the user the one thing the message names:
  - NOT STARTED: open Antigravity and make sure the Claude bridge automation is on.
  - HUB WINDOW: open the named conversation and type go.
  - NOT CLAIMED: look at the bridge conversation.
- **11 HELD or APPROVAL:** an approval word is pending in Antigravity.
- **12 TIMEOUT:** run `bridge.py status <id>`.

`bridge.py status` shows whether the gate is alive (its heartbeat), the gate's last log lines, and the unfinished requests.

## Never

- Never write a request or its `status:` line by hand, and never reuse a number. To redo a request, write a new one that names the old one.
- Never edit `AGENTS.md`, the bridge skill, the recipes or the gate without the user's OK.
- Never put passwords, one-time codes, tokens or keys in a request.
- Claude Code never drives a browser itself, directly or by stepping the agent through clicks.
