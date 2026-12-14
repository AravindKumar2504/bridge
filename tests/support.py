"""Shared helpers for the tests: a temporary bridge folder, the gate with a stub agentapi, bridge.py."""
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE = os.path.join(ROOT, "antigravity", "gate.sh")
BRIDGE_PY = os.path.join(ROOT, "claude-code", "skills", "ask-antigravity", "scripts", "bridge.py")
STUB = os.path.join(ROOT, "tests", "stub", "agentapi")
TEMPLATE = os.path.join(ROOT, "bridge-template")
SAVED_CONV = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
NEW_CONV = "11111111-2222-3333-4444-555555555555"   # what the stub's new-conversation returns


class Sandbox:
    """A temporary bridge folder (copied from bridge-template), gate state and a stub agentapi."""

    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix="switchyard-test-")
        self.bridge = os.path.join(self.tmp, "bridge")
        shutil.copytree(TEMPLATE, self.bridge)
        self.state = os.path.join(self.tmp, "state")
        os.makedirs(self.state)
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        shutil.copy(STUB, os.path.join(self.bin, "agentapi"))
        os.chmod(os.path.join(self.bin, "agentapi"), stat.S_IRWXU)
        self.stub_log = os.path.join(self.tmp, "agentapi-calls.log")
        self.stub_fail = os.path.join(self.tmp, "agentapi-fail")
        self.out = ""

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # paths and files
    def path(self, *parts):
        return os.path.join(self.bridge, *parts)

    def req_path(self, rid):
        return self.path("requests", rid + ".md")

    def state_path(self, name):
        return os.path.join(self.state, name)

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def read(self, path):
        with open(path, encoding="utf-8") as f:
            return f.read()

    def request(self, rid, status, action=None):
        """A request file; its body has a status line that must never count."""
        lines = ["---", f"id: {rid}", f"status: {status}"]
        if action:
            lines.append(f"action: {action}")
        lines += ["priority: 2", "---", "", "# Test request", "", "status: open (a body line like this must never count)"]
        self.write(self.req_path(rid), "\n".join(lines) + "\n")

    def status_line(self, rid):
        for line in self.read(self.req_path(rid)).splitlines():
            if line.lower().startswith("status:"):
                return line
        return None

    def set_status(self, rid, status):
        """What the Antigravity agent does to claim or finish a request: rewrite the first status line."""
        text = re.sub(r"(?im)^status:.*$", f"status: {status}", self.read(self.req_path(rid)), count=1)
        self.write(self.req_path(rid), text)

    def make_old(self, path, seconds):
        t = time.time() - seconds
        os.utime(path, (t, t))

    def gate_log(self):
        p = self.path(".gate", "log")
        return self.read(p) if os.path.exists(p) else ""

    def heartbeat(self, age=0):
        p = self.path(".gate", "heartbeat")
        self.write(p, time.strftime("%Y-%m-%d %H:%M:%S %Z") + "\n")
        if age:
            self.make_old(p, age)

    def log_line(self, text):
        os.makedirs(self.path(".gate"), exist_ok=True)
        with open(self.path(".gate", "log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")

    # running the two programs
    def run_gate(self):
        """Run the gate once; return the agentapi calls it made (one line each)."""
        if os.path.exists(self.stub_log):
            os.remove(self.stub_log)
        env = dict(os.environ, BRIDGE_DIR=self.bridge, ANTIGRAVITY_EXECUTABLE_DATA_DIR=self.state,
                   PATH=self.bin + os.pathsep + os.environ.get("PATH", ""),
                   STUB_LOG=self.stub_log, STUB_FAIL=self.stub_fail)
        r = subprocess.run(["bash", GATE], env=env, capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise AssertionError(f"gate.sh exited {r.returncode}: {r.stderr}")
        self.out = r.stdout
        if not os.path.exists(self.stub_log):
            return []
        return self.read(self.stub_log).splitlines()

    def bridge_py(self, *args, stdin="", scale="300", timeout=60):
        """Run bridge.py against this sandbox; waits run `scale` times faster than real time."""
        env = dict(os.environ, BRIDGE_DIR=self.bridge, BRIDGE_TIME_SCALE=scale)
        return subprocess.run([sys.executable, "-I", BRIDGE_PY, *args], input=stdin, env=env,
                              capture_output=True, text=True, timeout=timeout)
