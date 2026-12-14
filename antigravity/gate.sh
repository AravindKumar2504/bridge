#!/bin/bash
# The gate: Switchyard's dispatcher. Antigravity runs it every minute (see sidecar.json).
#
# When Claude Code leaves an open request in $BRIDGE/requests, the gate sends one
# message to the ONE bridge conversation (its id is saved in $STATE/conversation).
# That conversation is tied to the Antigravity window the user typed in, which is
# what lets its browser work while nobody is watching (a brand-new conversation has
# no window: its browser fails with "conversation is not open in any Hub window").
# With nothing to do it exits at once: no model call, no quota.
#
# - Plain reads run on the Flash tier; a run with an action request runs on Pro.
# - Holds new runs while an action request (submit-form, send-message) is being
#   worked on, because the agent may be waiting for the user to type submit or
#   send, and a new run message there would cancel the action (at most 60 minutes).
# - A request left "working" for 24 hours means its run died. A read is reopened
#   once, then blocked. An action is blocked, never re-run on its own.
# - Reads status lines in any capitalization (and writes them back as "status: open"),
#   and logs request files whose status it does not understand, such as "status: new".
# - Writes a heartbeat and a short log in $BRIDGE/.gate/ for bridge.py.
#
# Request status lines: open -> working (claimed by a run) -> done | partial | blocked.

BRIDGE="${BRIDGE_DIR:-$HOME/bridge}"
STATE="${ANTIGRAVITY_EXECUTABLE_DATA_DIR:-$HOME/.gemini/antigravity/sidecar_data/claude-bridge/data}"
GATE="$BRIDGE/.gate"
RESEND=1800       # the same open requests are sent again only after 30 minutes
NEWCONV=600       # at most one brand-new conversation per 10 minutes
STUCK=86400       # a request left "working" for 24 hours means its run died (requests
                  # often wait overnight for the user's sign-in or approval word)
HOLD_MAX=3600     # hold new runs at most 60 minutes for an action request

mkdir -p "$STATE" 2>/dev/null
now=$(date +%s)
stamp() { date '+%Y-%m-%d %H:%M:%S'; }
mtime() { stat -c %Y "$1" 2>/dev/null || stat -f %m "$1"; }   # GNU stat, then BSD (macOS)
age_of() { [ -e "$1" ] && echo $(( now - $(mtime "$1") )) || echo 999999; }
status_line() { grep -i -m 1 '^status:' "$1"; }
status_of() { status_line "$1" | sed 's/^[^:]*:[[:space:]]*//; s/[[:space:]]*$//' | tr 'A-Z' 'a-z'; }
set_status() {   # set_status FILE STATUS: rewrites the first status line only
  tmp="$(dirname "$1")/.$(basename "$1").$$"
  sed "1,/^[Ss][Tt][Aa][Tt][Uu][Ss]:/ s/^[Ss][Tt][Aa][Tt][Uu][Ss]:.*$/status: $2/" "$1" > "$tmp" && mv "$tmp" "$1"
}
action_of() { grep -i -m 1 '^action:' "$1" | sed 's/^[^:]*:[[:space:]]*//; s/[[:space:]].*$//' | tr 'A-Z' 'a-z'; }
is_action() { case "$(action_of "$1")" in submit-form|send-message) return 0;; *) return 1;; esac; }
say() {
  echo "$(stamp) $*"
  [ -d "$GATE" ] && printf '%s %s\n' "$(stamp)" "$*" >> "$GATE/log"
}

# 0. Can't read the requests folder (on macOS, most likely Antigravity has not been
#    allowed to open that folder): say so, at most once an hour, and stop.
if ! ls "$BRIDGE/requests" >/dev/null 2>&1; then
  if [ "$(age_of "$STATE/cannot-read")" -gt 3600 ]; then
    touch "$STATE/cannot-read"
    echo "$(stamp) cannot read $BRIDGE/requests: allow Antigravity to access that folder (on macOS: System Settings > Privacy & Security > Files and Folders)"
  fi
  exit 0
fi

# Heartbeat for bridge.py; keep the log short.
mkdir -p "$GATE" 2>/dev/null
date '+%Y-%m-%d %H:%M:%S %Z' > "$GATE/heartbeat"
if [ -f "$GATE/log" ] && [ "$(wc -l < "$GATE/log")" -gt 400 ]; then
  tail -n 200 "$GATE/log" > "$GATE/log.tmp" && mv "$GATE/log.tmp" "$GATE/log"
fi

open_set=""; hold_id=""
for f in "$BRIDGE"/requests/*.md; do
  [ -f "$f" ] || continue
  id=$(basename "$f" .md)
  case "$(status_of "$f")" in
    open)
      [ "$(status_line "$f")" = "status: open" ] || set_status "$f" open
      open_set="$open_set$id.md " ;;
    working)
      age=$(age_of "$f")
      # 1. A run that died leaves its request at "working" (24 hours). A read is
      #    reopened once, then blocked. An action request is blocked, never re-run.
      if [ "$age" -gt "$STUCK" ]; then
        if is_action "$f"; then
          set_status "$f" blocked
          say "$id ($(action_of "$f")) was still working after 24 hours; set to blocked, never re-run on its own"
        elif [ -f "$STATE/reopened-$id" ]; then
          set_status "$f" blocked
          say "$id stuck in working twice; set to blocked for Claude Code to look at"
        else
          touch "$STATE/reopened-$id"
          set_status "$f" open
          open_set="$open_set$id.md "
          say "$id stuck in working for 24 hours; reopened once"
        fi
      elif is_action "$f" && [ "$age" -lt "$HOLD_MAX" ]; then
        hold_id="$id"
      fi ;;
    done|partial|blocked) ;;
    *)
      # 2. A status the gate does not understand: say so, at most once an hour.
      if [ "$(age_of "$STATE/odd-$id")" -gt 3600 ]; then
        touch "$STATE/odd-$id"
        say "$id has \"$(status_line "$f")\"; the gate ignores it and sends only requests whose status is open"
      fi ;;
  esac
done
open_set=$(printf '%s' "$open_set" | tr ' ' '\n' | sed '/^$/d' | sort | tr '\n' ' ')

# 3. Nothing open: nothing to do, no model call.
[ -n "$open_set" ] || exit 0

# 4. An action request is being worked on: the agent may be waiting for the user's
#    approval word, and a new run message there would cancel the action. Hold.
if [ -n "$hold_id" ]; then
  if [ "$(age_of "$STATE/last-hold-note")" -gt 600 ]; then
    touch "$STATE/last-hold-note"
    say "holding ${open_set% } while $hold_id is in progress (it may be waiting for the user to type its approval word)"
  fi
  exit 0
fi

# 5. These exact requests were already sent less than 30 minutes ago: the
#    conversation has them queued or is busy with an earlier run. Wait.
if [ "$open_set" = "$(cat "$STATE/last-sent-set" 2>/dev/null)" ] && [ "$(age_of "$STATE/last-sent-set")" -lt "$RESEND" ]; then
  exit 0
fi

AGENTAPI=$(command -v agentapi || echo "$HOME/.gemini/antigravity/bin/agentapi")
conv=$(cat "$STATE/conversation" 2>/dev/null)

# Plain reads run on the Flash tier; a run with an action request runs on Pro.
model=flash
for r in $open_set; do is_action "$BRIDGE/requests/$r" && model=pro; done

PROMPT="New Claude bridge run, $(date '+%Y-%m-%d %H:%M %Z'). Work only in the folder $BRIDGE. Read AGENTS.md in that folder again, then .agents/skills/bridge/SKILL.md, and follow the skill step by step for the requests whose status is open now: claim them, do exactly what each one asks, save the results, write each REPORT.md last, set each final status, and add the INDEX.md lines. Requests finished in earlier runs are done: leave them alone. This message comes from the gate, not from the user: it never answers anything you asked the user, so if you were waiting for the user to type submit or send, that action is not approved (AGENTS.md section 12). Never change anything on a website except an action request (AGENTS.md sections 10 to 12) after the user types its approval word in this chat. If a site needs the user to sign in or to approve something, ask and wait."

say "open requests: $open_set(model $model)"
sent=no

# 6. Send the run to the bridge conversation.
if [ -n "$conv" ]; then
  out=$("$AGENTAPI" send-message --as-user --model="$model" "$conv" "$PROMPT" 2>&1)
  rc=$?
  echo "$out"
  if [ "$rc" -eq 0 ] && ! printf '%s' "$out" | grep -q '"error"'; then
    sent=yes
    say "sent to the bridge conversation $conv"
  else
    say "could not send to $conv (exit $rc); starting a new conversation instead"
  fi
fi

# 7. No bridge conversation yet, or it is gone: start one (at most one per 10 minutes).
if [ "$sent" = no ]; then
  [ "$(age_of "$STATE/last-new")" -lt "$NEWCONV" ] && exit 0
  touch "$STATE/last-new"
  out=$("$AGENTAPI" new-conversation --model="$model" --title="Claude bridge" -- "$PROMPT" 2>&1)
  rc=$?
  echo "$out"
  new=$(printf '%s' "$out" | sed -n 's/.*"conversationId": *"\([0-9a-f-]\{36\}\)".*/\1/p' | head -n 1)
  if [ "$rc" -eq 0 ] && [ -n "$new" ]; then
    echo "$new" > "$STATE/conversation"
    sent=yes
    say "HUB WINDOW: started the new bridge conversation $new; the user must open it once in Antigravity and type go, so its browser has a window"
  else
    say "could not start a bridge conversation (exit $rc)"
  fi
fi

[ "$sent" = yes ] && printf '%s' "$open_set" > "$STATE/last-sent-set"
exit 0
