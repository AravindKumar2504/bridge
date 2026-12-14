# Model triage: Switchyard's next layer

**Status: a design. Nothing in this document is built yet.** Today Switchyard is the browser lane described in the [README](../README.md); this page is the plan for the layer above it.

The idea: pick a lane for every task, not only for browser work. A small local model scores each task, the cheapest lane that can safely do it takes it, and a failed check moves the task up a lane.

## Lanes

| Lane | Model | Effort | Typical tasks |
|---|---|---|---|
| local | Qwen3-8B on Ollama, behind a small MCP server | offline | extract fields, summarize, redact |
| quick | Claude Haiku | low | search, read, list |
| worker | Claude Sonnet | medium | bounded edits with tests |
| deep | Claude Opus | high, with extended thinking when it matters | design, bugs of unknown cause, anything that ships |
| browser | the Gemini agent in Antigravity (this repository) | Flash for reads, Pro for actions | pages behind sign-ins, forms, messages |

Reading a saved page is a local-lane job too: the browser agent saves the page, and the local model pulls the fields from the saved copy instead of the browser model re-typing them.

## The loop

```text
task
  -> triage: a prompt hook asks local Qwen3-8B (1 to 3 s, no API cost) to score it on
       stakes, ambiguity, checkability, size, needs a browser, private data
  -> one lane, from the table above
  -> check: tests, a JSON schema, or an exact match against the saved page
       fails -> the task moves up one lane and runs again
  -> an irreversible step (submit, send, push, pay) -> the deep lane plus typed human approval
  -> log: lane, model, effort, tokens, time, pass or fail, human approvals
```

It is built only from Claude Code's own pieces (subagents, skills, hooks and MCP servers), plus Ollama for the local lane and this repository's bridge for the browser lane. A hook cannot switch the session's model, so the triage hook adds a one-line routing note and the task goes to that lane's subagent. The lane is picked when a task starts, because switching models in the middle of a session loses the prompt cache.

## Two safety rules

1. **Escalate only.** The small model can move a task up a lane, never down.
2. **Irreversible means deep.** Anything irreversible (submit, send, push, pay) goes to the deep lane plus typed human approval, whatever its score.

## Evaluation plan

- **Tasks:** about 60 real tasks, each with an automatic pass or fail check. They mix repository reads, small fixes with tests, field extraction, public-page reads, and a few hard design or debugging tasks.
- **Four setups:**
  1. Claude Opus at maximum effort for everything;
  2. Claude Opus at high effort;
  3. Claude Sonnet with Opus as its advisor;
  4. Switchyard's triage.
- **Reported for each setup:** Claude tokens, wall-clock time, pass rate, escalations and human approvals. If plain lower effort wins, that is the finding.
