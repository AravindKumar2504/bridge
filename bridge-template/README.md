# The bridge folder

Claude Code and the Antigravity agent meet here. It runs on its own:

1. Claude Code writes what it needs into `requests/` (with the ask-antigravity skill).
2. The **Claude bridge** automation in Antigravity checks every minute. When a request is waiting, it sends a run to one Antigravity conversation, which opens the pages, copies exactly what was asked, and saves it into `results/`. With nothing waiting it does nothing and uses no quota.
3. Claude Code reads the results and does the actual work.

The agent only reads, with two exceptions Claude Code can ask for: submitting one form (`submit-form`) and sending messages (`send-message`), in AGENTS.md sections 10 to 12. Each waits until you type `submit` or `send` in the bridge conversation, and new runs wait too while it does (up to 60 minutes).

## If Claude Code says HUB WINDOW

The bridge conversation lost its window: Antigravity was quit, its window was closed, or the gate had to start a new conversation. Open Antigravity, open the conversation the message names (titled **Claude bridge**) and type `go`. The run redoes whatever it missed.

## Running it by hand

Add this folder as a project in Antigravity and type `/bridge` in a conversation there. You can also ask in plain words; the agent files your ask as a request first (AGENTS.md section 8).

## Stopping it

Automations, Claude bridge, turn it off. Nothing runs until you turn it back on.

## Quota

Every step of a run uses your Antigravity quota, and the one bridge conversation grows with every run. The gate cannot compact it for you (a `/compact` sent through agentapi arrives as a plain message), so type `/compact` in it yourself while nothing is running, or let Antigravity compact it once it gets long. Plain reads run on the Flash tier, actions on Pro.

## What is where

- `AGENTS.md`: the rules the agent follows here.
- `.agents/skills/bridge/SKILL.md`: the steps of a run (also the `/bridge` command).
- `recipes/`: tips per site.
- `requests/`: Claude Code's asks, each with a `status:` line (open, working, done, partial, blocked).
- `results/<id>/`: what the agent saved for that request, with a `REPORT.md` (what it got, what it missed).
- `INDEX.md`: one line per finished request.
- `uploads/<id>/`: files Claude Code staged for an action.
- `.gate/`: the automation's heartbeat and log (bridge.py reads them to tell whether runs are flowing).
