#!/usr/bin/env python3
"""Claude Code's side of the Antigravity bridge.

  bridge.py new    write one request (exact format, next free number, files staged)
  bridge.py wait   wait for that request's REPORT.md (run it in the background)
  bridge.py status show the gate's heartbeat, its recent log and unfinished requests

The Antigravity side is described in AGENTS.md in the bridge folder. The folder is
~/bridge unless BRIDGE_DIR names another one (the tests use a temporary copy).
"""
import argparse, datetime as dt, hashlib, os, re, shutil, sys, time

BRIDGE = os.path.expanduser(os.environ.get("BRIDGE_DIR", "~/bridge"))
REQ, RES, UPL, GATE = (os.path.join(BRIDGE, d) for d in ("requests", "results", "uploads", ".gate"))
ACTIONS = {"submit-form": ("10", "submit"), "send-message": ("11", "send")}   # AGENTS.md section, approval word
FINAL = {"done", "partial", "blocked"}
SCALE = float(os.environ.get("BRIDGE_TIME_SCALE", "1"))  # tests only: run the waits faster


def secs(n):
    return n / SCALE


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def front(path):
    """The request's front matter as a dict (first block between --- lines)."""
    out = {}
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError:
        return out
    if not lines or lines[0].strip() != "---":
        return out
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" in line:
            k, v = line.split(":", 1)
            out.setdefault(k.strip().lower(), v.strip())
    return out


def status_of(rid):
    return front(os.path.join(REQ, rid + ".md")).get("status", "").lower()


def next_number():
    nums = [0]
    for d in (REQ, RES, UPL):
        for name in os.listdir(d) if os.path.isdir(d) else []:
            m = re.match(r"(\d{3,})-", name)
            if m:
                nums.append(int(m.group(1)))
    return max(nums) + 1


def files_table(rows):
    out = ["| File | Bytes | SHA-256 |", "|---|---|---|"]
    out += [f"| {n} | {s} | `{h}` |" for n, s, h in rows]
    return "\n".join(out)


def cmd_new(a):
    if not os.path.isdir(REQ):
        sys.exit(f"no bridge folder at {BRIDGE}")
    slug = re.sub(r"[^a-z0-9]+", "-", a.slug.lower()).strip("-")
    if not slug:
        sys.exit("--slug needs letters or digits")
    if a.action and a.action not in ACTIONS:
        sys.exit(f"--action must be one of {', '.join(ACTIONS)}")
    body = open(a.body_file, encoding="utf-8").read() if a.body_file else ("" if sys.stdin.isatty() else sys.stdin.read())
    if a.action == "submit-form":
        if not a.url:
            sys.exit("submit-form needs --url (the page with the form)")
        if not (a.files or a.upload_dir or a.answers_file):
            sys.exit("submit-form needs --files, --upload-dir or --answers-file")
    elif not body.strip():
        sys.exit("give the request body with --body-file or on stdin (sections: Why, Get, Save to, Done when)")
    for f in a.files or []:
        if not os.path.isfile(f):
            sys.exit(f"no such file: {f}")
    if a.upload_dir and not os.path.isdir(a.upload_dir):
        sys.exit(f"no such folder: {a.upload_dir}")
    if a.answers_file and not os.path.isfile(a.answers_file):
        sys.exit(f"no such file: {a.answers_file}")

    # Stage uploads first (under a temporary name), so the request never appears before its files.
    staging, rows = None, []
    if a.files or a.upload_dir or a.answers_file:
        os.makedirs(UPL, exist_ok=True)
        staging = os.path.join(UPL, f".staging-{os.getpid()}")
        shutil.rmtree(staging, ignore_errors=True)
        if a.upload_dir:
            shutil.copytree(a.upload_dir, staging)
        else:
            os.makedirs(staging)
        for f in a.files or []:
            shutil.copy2(f, os.path.join(staging, os.path.basename(f)))
        if a.answers_file:
            shutil.copy2(a.answers_file, os.path.join(staging, "answers.md"))
        for root, _, names in sorted(os.walk(staging)):
            for n in sorted(names):
                p = os.path.join(root, n)
                rows.append((os.path.relpath(p, staging), os.path.getsize(p), sha256(p)))

    created = dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")
    n = next_number()
    for _ in range(50):
        rid = f"{n:03d}-{slug}"
        final = os.path.join(REQ, rid + ".md")
        if os.path.exists(final) or os.path.exists(os.path.join(UPL, rid)):
            n += 1
            continue
        head = ["---", f"id: {rid}", "status: open", f"priority: {a.priority}", f"created: {created}",
                f"by: {a.by}", f"sites: {a.sites}", f"recipe: {a.recipe or 'none'}"]
        if a.url:
            head.append(f"url: {a.url}")
        if a.action:
            head.append(f"action: {a.action}")
        if a.resubmit:
            head.append("resubmit: yes")
        head.append("---")
        text = "\n".join(head) + "\n\n# " + a.title.strip() + "\n\n"
        if a.action == "submit-form":
            has_answers = any(r[0] == "answers.md" for r in rows)
            files_rows = [r for r in rows if r[0] != "answers.md"]
            text += (f"## Why\n\n{a.why or 'The user asked Claude Code to submit this form through Antigravity.'}\n\n"
                     f"## Page\n\n- URL: {a.url}\n- Resubmit: {'yes' if a.resubmit else 'no'}\n"
                     f"- Answers: {f'`uploads/{rid}/answers.md`' if has_answers else 'none (no fields to fill)'}\n\n"
                     f"## Files (in `uploads/{rid}/` in this folder)\n\n{files_table(files_rows)}\n\n"
                     f"## Steps\n\nFollow AGENTS.md section 10 exactly (steps 1 to 4) and section 12. Ask the user to type "
                     f"`submit` before you touch the form, and fill or attach nothing before they do.\n\n"
                     f"## Save to\n\n- `results/{rid}/REPORT.md` with the confirmation from step 4.\n\n"
                     f"## Done when\n\n- The page confirms the submission and REPORT.md holds its confirmation text, "
                     f"or the request is `blocked` with the reason.\n")
            if body.strip():
                text += "\n## More from Claude Code\n\n" + body.strip() + "\n"
        else:
            text += body.strip() + "\n"
            if rows:
                text += f"\n## Files (in `uploads/{rid}/` in this folder)\n\n{files_table(rows)}\n"
            if a.action:
                sec, word = ACTIONS[a.action]
                text += (f"\n## Approval\n\nFollow AGENTS.md section {sec} and section 12: change nothing on the site "
                         f"before the user types `{word}` in the bridge conversation.\n")
        if staging:
            try:
                os.rename(staging, os.path.join(UPL, rid))
            except OSError:
                n += 1
                continue
        tmp = os.path.join(REQ, f".{rid}.{os.getpid()}.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        try:
            os.link(tmp, final)          # fails if another session took this number meanwhile
        except FileExistsError:
            os.unlink(tmp)
            if staging:
                os.rename(os.path.join(UPL, rid), staging)
            n += 1
            continue
        os.unlink(tmp)
        print(f"REQUEST {rid}")
        print(f"file: {final}")
        if rows:
            print(f"staged {len(rows)} file(s) in uploads/{rid}/")
        print(f"next: run `bridge.py wait {rid}` in the background (run_in_background)")
        return
    sys.exit("could not find a free request number")


def latest_report(rid):
    base = os.path.join(RES, rid)
    runs = []
    if os.path.isdir(base):
        for name in os.listdir(base):
            m = re.fullmatch(r"run-(\d+)", name)
            if m and os.path.isfile(os.path.join(base, name, "REPORT.md")):
                runs.append((int(m.group(1)), os.path.join(base, name, "REPORT.md")))
    if runs:
        return max(runs)[1]
    p = os.path.join(base, "REPORT.md")
    return p if os.path.isfile(p) else None


def gate_state():
    hb = os.path.join(GATE, "heartbeat")
    age = time.time() - os.path.getmtime(hb) if os.path.exists(hb) else None
    log = []
    try:
        log = open(os.path.join(GATE, "log"), encoding="utf-8").read().splitlines()
    except OSError:
        pass
    return age, log


def log_since(log, since):
    """Gate log lines written at or after `since` (the gate writes local time)."""
    out = []
    for line in log:
        try:
            t = dt.datetime.strptime(line[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        if t >= since:
            out.append(line)
    return out


def finish(code, *lines):
    for line in lines:
        print(line)
    sys.exit(code)


def cmd_wait(a):
    rid = a.id[:-3] if a.id.endswith(".md") else a.id
    path = os.path.join(REQ, rid + ".md")
    if not os.path.isfile(path):
        sys.exit(f"no request {rid} in {REQ}")
    action = front(path).get("action", "")
    start = time.time()
    since = dt.datetime.now() - dt.timedelta(minutes=2)
    open_since = working_since = None
    missing_report_since = None
    while True:
        st = status_of(rid)
        now = time.time()
        if st in FINAL:
            rep = latest_report(rid)
            if rep is None:
                missing_report_since = missing_report_since or now
                if now - missing_report_since < secs(60):
                    time.sleep(secs(3))
                    continue
                finish(0, f"FINISHED {rid}: status {st}, but no REPORT.md was written. Look in {os.path.join(RES, rid)}.")
            with open(rep, encoding="utf-8") as f:
                lines = f.read().splitlines()
            finish(0, f"FINISHED {rid}: status {st}", f"report: {rep}", "", *lines[: a.lines],
                   *(["", f"(report continues: {len(lines) - a.lines} more lines)"] if len(lines) > a.lines else []))
        age, log = gate_state()
        recent = log_since(log, since)
        held = log_since(log, dt.datetime.now() - dt.timedelta(minutes=15))
        if st == "open":
            open_since = open_since or now
            waited = now - open_since
            if age is None or age > 180:
                if waited > secs(120):
                    finish(10, f"NOT STARTED {rid}: the gate has not run for "
                               f"{'ever' if age is None else str(int(age // 60)) + ' min'}.",
                           "Antigravity is closed or its Claude bridge automation is off. Ask the user to open Antigravity "
                           "(Automations, Claude bridge, on). The request stays open and runs once the gate is back.")
            elif any("HUB WINDOW" in l for l in recent):
                finish(10, f"HUB WINDOW {rid}: the gate had to start a new bridge conversation.",
                       *[l for l in recent if "HUB WINDOW" in l][-1:],
                       "Ask the user to open that conversation in Antigravity and type go.")
            elif any("holding" in l for l in held) and waited > secs(360):
                finish(11, f"HELD {rid}: the gate is holding new runs behind an action that waits for the user's approval word.",
                       *[l for l in held if "holding" in l][-1:],
                       "Ask the user to answer it (submit, send or no) in the bridge conversation in Antigravity; "
                       "runs resume after that, or by themselves within 60 minutes.")
            elif waited > secs(900):
                finish(10, f"NOT CLAIMED {rid}: open for {int(waited // 60)} min although the gate is running.",
                       *(recent[-3:] or ["(no gate log lines since the request was written)"]),
                       "The bridge conversation may be busy or stuck. Ask the user to look at it in Antigravity.")
        elif st == "working":
            working_since = working_since or now
            if action in ACTIONS and not a.no_approval_notice and now - working_since > secs(120):
                sec, word = ACTIONS[action]
                finish(11, f"APPROVAL {rid}: Antigravity is working on this {action} request and will ask the user "
                           f"to type `{word}` in the bridge conversation (AGENTS.md section {sec}).",
                       "Tell the user to open Antigravity, check what it shows, and type the word only if it is right. "
                       f"Then run `bridge.py wait {rid} --no-approval-notice` to wait for the result.")
        if now - start > secs(a.max_min * 60):
            finish(12, f"TIMEOUT {rid}: still {st or 'unknown'} after {a.max_min} min.",
                   *(recent[-3:] or []), f"Run `bridge.py status {rid}` and look in Antigravity.")
        time.sleep(secs(3))


def cmd_status(a):
    age, log = gate_state()
    print("gate: " + ("no heartbeat yet (is the Claude bridge automation on?)" if age is None else
                      f"last ran {int(age)} s ago" + ("  <- STALE: Antigravity closed or the automation is off" if age > 180 else "")))
    for line in log[-a.lines:]:
        print("  log: " + line)
    if a.id:
        rid = a.id[:-3] if a.id.endswith(".md") else a.id
        print(f"{rid}: status {status_of(rid) or '(no such request)'}; report: {latest_report(rid) or 'none yet'}")
        return
    names = sorted(n[:-3] for n in os.listdir(REQ) if n.endswith(".md")) if os.path.isdir(REQ) else []
    pending = [(n, status_of(n)) for n in names if status_of(n) not in FINAL]
    print("unfinished requests: " + (", ".join(f"{n} ({s})" for n, s in pending) if pending else "none"))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help="write a request")
    n.add_argument("--slug", required=True, help="short name, e.g. example-page")
    n.add_argument("--title", required=True, help="one-line title for the request")
    n.add_argument("--sites", required=True, help='e.g. "example.com" or "app.example.com (signed in as the user)"')
    n.add_argument("--by", required=True, help='e.g. "Claude Code (research session), at the user\'s ask"')
    n.add_argument("--recipe", help="e.g. recipes/example-site.md")
    n.add_argument("--priority", default="2", help="1 runs first (default 2)")
    n.add_argument("--action", help="submit-form | send-message (only when the user asked for that action)")
    n.add_argument("--body-file", help="markdown body (Why, Get, Save to, Done when); stdin also works")
    n.add_argument("--url", help="the page to act on (required for submit-form)")
    n.add_argument("--files", nargs="+", help="files to stage in uploads/<id>/")
    n.add_argument("--upload-dir", help="a prepared folder to stage as uploads/<id>/")
    n.add_argument("--answers-file", help="submit-form: every field's answer, staged as answers.md")
    n.add_argument("--why", help="submit-form: one line on why")
    n.add_argument("--resubmit", action="store_true", help="submit-form: allow a new submission over an earlier one")
    n.set_defaults(func=cmd_new)
    w = sub.add_parser("wait", help="wait for a request's report")
    w.add_argument("id")
    w.add_argument("--max-min", type=int, default=90)
    w.add_argument("--lines", type=int, default=60, help="report lines to print")
    w.add_argument("--no-approval-notice", action="store_true")
    w.set_defaults(func=cmd_wait)
    s = sub.add_parser("status", help="gate heartbeat, log and unfinished requests")
    s.add_argument("id", nargs="?")
    s.add_argument("--lines", type=int, default=5)
    s.set_defaults(func=cmd_status)
    a = p.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
