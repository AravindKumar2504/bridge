"""Requests end to end: bridge.py writes them, the gate sends them, and bridge.py reads the
report. The test plays the Antigravity agent's part with plain file writes; no model runs."""
import os
import re
import unittest

from support import SAVED_CONV, Sandbox


class EndToEndTest(unittest.TestCase):
    def setUp(self):
        self.s = Sandbox()
        self.s.write(self.s.state_path("conversation"), SAVED_CONV + "\n")

    def tearDown(self):
        self.s.close()

    def new(self, *args, body="## Why\nTest.\n"):
        r = self.s.bridge_py("new", *args, stdin=body)
        self.assertEqual(r.returncode, 0, r.stderr)
        return re.search(r"REQUEST (\S+)", r.stdout).group(1)

    def test_a_read_request_round_trip(self):
        body = ("## Why\nDemo.\n\n## Get\n1. https://example.com: the page title and first paragraph, exactly.\n\n"
                "## Save to\n- results/<id>/page.md, with the page URL.\n\n## Done when\n- page.md holds both.\n")
        rid = self.new("--slug", "example-page", "--title", "Copy the example.com page", "--sites", "example.com",
                       "--by", "Claude Code (demo)", body=body)
        self.assertEqual(rid, "001-example-page")
        calls = self.s.run_gate()
        self.assertEqual(len(calls), 1)
        self.assertIn("--model=flash", calls[0])

        # The agent claims it, saves the result, writes REPORT.md last, sets the status, adds the INDEX line.
        self.s.set_status(rid, "working")
        self.assertEqual(self.s.run_gate(), [], "a claimed request is not sent again")
        self.s.write(self.s.path("results", rid, "page.md"), "(page text)\n")
        self.s.write(self.s.path("results", rid, "REPORT.md"),
                     f"---\nrequest: {rid}\nstatus: done\n---\n## Captured\n- page.md: the title and first paragraph\n")
        self.s.set_status(rid, "done")
        with open(self.s.path("INDEX.md"), "a", encoding="utf-8") as f:
            f.write(f"- 2026-12-14 17:05 EST | {rid} | done | results/{rid}/REPORT.md\n")

        r = self.s.bridge_py("wait", rid)
        self.assertEqual(r.returncode, 0)
        self.assertIn(f"FINISHED {rid}: status done", r.stdout)
        self.assertEqual(self.s.run_gate(), [], "nothing left to do")

    def test_an_action_holds_a_later_read_until_it_is_answered(self):
        pdf = os.path.join(self.s.tmp, "form.pdf")
        self.s.write(pdf, "x")
        form = self.new("--action", "submit-form", "--slug", "upload", "--title", "Upload one file",
                        "--sites", "forms.example.com", "--by", "test", "--url", "https://forms.example.com/u",
                        "--files", pdf)
        self.assertIn("--model=pro", self.s.run_gate()[0])
        self.s.set_status(form, "working")   # the agent has asked the user to type submit

        read = self.new("--slug", "later-read", "--title", "A read", "--sites", "example.com", "--by", "test")
        self.assertEqual(self.s.run_gate(), [], "held: a new run would cancel the pending approval")
        r = self.s.bridge_py("wait", read)
        self.assertEqual(r.returncode, 11)
        self.assertIn(f"HELD {read}", r.stdout)

        # The user answers, the action finishes, and the read goes out on flash.
        self.s.write(self.s.path("results", form, "REPORT.md"), f"---\nrequest: {form}\nstatus: done\n---\n")
        self.s.set_status(form, "done")
        calls = self.s.run_gate()
        self.assertEqual(len(calls), 1)
        self.assertIn("--model=flash", calls[0])


if __name__ == "__main__":
    unittest.main()
