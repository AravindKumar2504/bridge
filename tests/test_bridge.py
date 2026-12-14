"""bridge.py (Claude Code's side), run against a temporary bridge folder."""
import hashlib
import os
import re
import subprocess
import sys
import threading
import time
import unittest

from support import BRIDGE_PY, Sandbox


def later(seconds, *steps):
    """Run steps in the background after a delay: the test plays the Antigravity agent's part."""
    def go():
        time.sleep(seconds)
        for step in steps:
            step()
    t = threading.Thread(target=go)
    t.start()
    return t


class NewRequestTest(unittest.TestCase):
    def setUp(self):
        self.s = Sandbox()

    def tearDown(self):
        self.s.close()

    def new(self, *args, body="## Why\nTest.\n\n## Get\n1. https://example.com: the title.\n"):
        return self.s.bridge_py("new", *args, stdin=body)

    def test_a_read_request_gets_the_next_number_and_an_exact_status_line(self):
        self.s.request("012-older", "working")
        r = self.new("--slug", "Example Page!", "--title", "Copy the example page", "--sites", "example.com",
                     "--by", "Claude Code (test)")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("REQUEST 013-example-page", r.stdout)
        text = self.s.read(self.s.req_path("013-example-page"))
        head = text.split("---")[1].strip().splitlines()
        self.assertEqual(head[0], "id: 013-example-page")
        self.assertEqual(head[1], "status: open")
        self.assertIn("sites: example.com", head)
        self.assertIn("recipe: none", head)
        self.assertIn("# Copy the example page", text)
        self.assertIn("1. https://example.com: the title.", text)

    def test_numbers_also_skip_past_results_and_uploads(self):
        os.makedirs(self.s.path("results", "020-old"))
        os.makedirs(self.s.path("uploads", "021-old"))
        r = self.new("--slug", "next", "--title", "t", "--sites", "example.com", "--by", "test")
        self.assertIn("REQUEST 022-next", r.stdout)

    def test_submit_form_stages_files_with_sizes_and_hashes_before_the_request_appears(self):
        pdf = os.path.join(self.s.tmp, "report.pdf")
        answers = os.path.join(self.s.tmp, "my-answers.md")
        self.s.write(pdf, "hello pdf")
        self.s.write(answers, "Name: Test\n")
        r = self.s.bridge_py("new", "--action", "submit-form", "--slug", "upload", "--title", "Upload the report",
                             "--sites", "forms.example.com", "--by", "test", "--url", "https://forms.example.com/upload",
                             "--files", pdf, "--answers-file", answers)
        self.assertEqual(r.returncode, 0, r.stderr)
        rid = re.search(r"REQUEST (\S+)", r.stdout).group(1)
        staged = sorted(os.listdir(self.s.path("uploads", rid)))
        self.assertEqual(staged, ["answers.md", "report.pdf"])
        text = self.s.read(self.s.req_path(rid))
        self.assertIn("action: submit-form", text)
        self.assertIn("url: https://forms.example.com/upload", text)
        digest = hashlib.sha256(b"hello pdf").hexdigest()
        self.assertIn(f"| report.pdf | 9 | `{digest}` |", text)
        self.assertIn("Ask the user to type `submit` before you touch the form", text)
        self.assertNotIn(".staging-", " ".join(os.listdir(self.s.path("uploads"))))

    def test_send_message_needs_no_files_and_names_its_approval_word(self):
        body = "## Why\nFollow up.\n\n## People\n1. Sam Lee, expect: one-from-user\n   Message: Thanks again!\n"
        r = self.new("--action", "send-message", "--slug", "follow-up", "--title", "One follow-up",
                     "--sites", "chat.example.com", "--by", "test", body=body)
        self.assertEqual(r.returncode, 0, r.stderr)
        rid = re.search(r"REQUEST (\S+)", r.stdout).group(1)
        text = self.s.read(self.s.req_path(rid))
        self.assertIn("## Approval", text)
        self.assertIn("Follow AGENTS.md section 11 and section 12", text)
        self.assertIn("before the user types `send`", text)

    def test_bad_requests_are_refused_and_leave_nothing_behind(self):
        cases = [
            ("unknown action", ["--action", "delete-everything"]),
            ("submit-form without --url", ["--action", "submit-form", "--files", BRIDGE_PY]),
            ("submit-form without files", ["--action", "submit-form", "--url", "https://forms.example.com"]),
            ("a missing file", ["--action", "submit-form", "--url", "https://forms.example.com", "--files", "/no/such/file"]),
            ("a slug with no letters", ["--slug", "!!!"]),
        ]
        for name, extra in cases:
            with self.subTest(name):
                args = ["--slug", "x", "--title", "t", "--sites", "example.com", "--by", "test"]
                if "--slug" in extra:
                    args = args[2:]
                r = self.new(*args, *extra)
                self.assertNotEqual(r.returncode, 0)
        r = self.new("--slug", "x", "--title", "t", "--sites", "example.com", "--by", "test", body="")
        self.assertNotEqual(r.returncode, 0, "a read request without a body")
        self.assertEqual([n for n in os.listdir(self.s.path("requests")) if n.endswith(".md")], [])
        self.assertEqual([n for n in os.listdir(self.s.path("uploads")) if not n.startswith(".git")], [])

    def test_two_sessions_writing_at_once_get_different_numbers(self):
        env = dict(os.environ, BRIDGE_DIR=self.s.bridge)
        procs = [subprocess.Popen([sys.executable, "-I", BRIDGE_PY, "new", "--slug", "same", "--title", f"t{i}",
                                   "--sites", "example.com", "--by", "test"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
                 for i in range(5)]
        outs = [p.communicate("## Why\nParallel.\n", timeout=60)[0] for p in procs]
        ids = sorted(re.search(r"REQUEST (\S+)", o).group(1) for o in outs)
        self.assertEqual(len(set(ids)), 5, ids)
        names = os.listdir(self.s.path("requests"))
        self.assertFalse([n for n in names if n.endswith(".tmp")], names)


class WaitTest(unittest.TestCase):
    def setUp(self):
        self.s = Sandbox()
        self.s.heartbeat()

    def tearDown(self):
        self.s.close()

    def report(self, rid, status, sub=""):
        self.s.write(self.s.path("results", rid, sub, "REPORT.md"),
                     f"---\nrequest: {rid}\nstatus: {status}\n---\n## Captured\n- page.md: the page text\n")

    def test_a_finished_request_prints_its_report(self):
        self.s.request("001-read", "open")
        t = later(0.3, lambda: self.s.set_status("001-read", "working"),
                  lambda: self.report("001-read", "done"),
                  lambda: self.s.set_status("001-read", "done"))
        r = self.s.bridge_py("wait", "001-read")
        t.join()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("FINISHED 001-read: status done", r.stdout)
        self.assertIn("- page.md: the page text", r.stdout)

    def test_a_rerun_report_wins(self):
        self.s.request("001-read", "done")
        self.report("001-read", "partial")
        self.report("001-read", "done", "run-2")
        r = self.s.bridge_py("wait", "001-read")
        self.assertEqual(r.returncode, 0)
        self.assertIn(os.path.join("run-2", "REPORT.md"), r.stdout)

    def test_a_final_status_without_a_report_still_returns(self):
        self.s.request("001-read", "blocked")
        r = self.s.bridge_py("wait", "001-read")
        self.assertEqual(r.returncode, 0)
        self.assertIn("no REPORT.md was written", r.stdout)

    def test_a_stopped_gate_is_not_started(self):
        self.s.heartbeat(age=600)
        self.s.request("001-read", "open")
        r = self.s.bridge_py("wait", "001-read")
        self.assertEqual(r.returncode, 10)
        self.assertIn("NOT STARTED 001-read", r.stdout)

    def test_a_new_bridge_conversation_asks_for_hub_window(self):
        self.s.request("001-read", "open")
        self.s.log_line("HUB WINDOW: started the new bridge conversation x; the user must open it once in Antigravity and type go")
        r = self.s.bridge_py("wait", "001-read")
        self.assertEqual(r.returncode, 10)
        self.assertIn("HUB WINDOW 001-read", r.stdout)

    def test_a_request_held_behind_an_action_says_held(self):
        self.s.request("002-read", "open")
        self.s.log_line("holding 002-read.md  while 001-form is in progress (it may be waiting for the user to type its approval word)")
        r = self.s.bridge_py("wait", "002-read")
        self.assertEqual(r.returncode, 11)
        self.assertIn("HELD 002-read", r.stdout)

    def test_a_request_nobody_claims_says_not_claimed(self):
        self.s.request("001-read", "open")
        r = self.s.bridge_py("wait", "001-read")
        self.assertEqual(r.returncode, 10)
        self.assertIn("NOT CLAIMED 001-read", r.stdout)

    def test_a_working_action_tells_the_user_to_type_the_word(self):
        self.s.write(self.s.req_path("001-form"), "---\nid: 001-form\nstatus: working\naction: submit-form\n---\n")
        r = self.s.bridge_py("wait", "001-form")
        self.assertEqual(r.returncode, 11)
        self.assertIn("APPROVAL 001-form", r.stdout)
        self.assertIn("type `submit`", r.stdout)

    def test_after_the_notice_it_waits_for_the_result(self):
        self.s.write(self.s.req_path("001-form"), "---\nid: 001-form\nstatus: working\naction: submit-form\n---\n")
        t = later(0.6, lambda: self.report("001-form", "blocked"), lambda: self.s.set_status("001-form", "blocked"))
        r = self.s.bridge_py("wait", "001-form", "--no-approval-notice")
        t.join()
        self.assertEqual(r.returncode, 0)
        self.assertIn("FINISHED 001-form: status blocked", r.stdout)

    def test_a_request_that_never_finishes_times_out(self):
        self.s.request("001-read", "working")
        r = self.s.bridge_py("wait", "001-read", "--max-min", "1")
        self.assertEqual(r.returncode, 12)
        self.assertIn("TIMEOUT 001-read", r.stdout)


class StatusTest(unittest.TestCase):
    def test_status_shows_the_heartbeat_the_log_and_unfinished_requests(self):
        s = Sandbox()
        try:
            s.heartbeat()
            s.log_line("open requests: 002-read.md (model flash)")
            s.request("001-old", "done")
            s.request("002-read", "open")
            s.request("003-form", "working", "submit-form")
            r = s.bridge_py("status")
            self.assertEqual(r.returncode, 0)
            self.assertRegex(r.stdout, r"gate: last ran \d+ s ago")
            self.assertIn("log: ", r.stdout)
            self.assertIn("unfinished requests: 002-read (open), 003-form (working)", r.stdout)
        finally:
            s.close()


if __name__ == "__main__":
    unittest.main()
