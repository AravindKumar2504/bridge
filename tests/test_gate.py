"""The gate (antigravity/gate.sh), run offline with a stub agentapi: no Antigravity, no model."""
import os
import unittest

from support import NEW_CONV, SAVED_CONV, Sandbox

HOUR = 3600
MIN = 60


class GateTest(unittest.TestCase):
    def setUp(self):
        self.s = Sandbox()
        self.s.write(self.s.state_path("conversation"), SAVED_CONV + "\n")

    def tearDown(self):
        self.s.close()

    def commands(self, calls):
        return [c.split()[0] for c in calls]

    # Nothing to do

    def test_nothing_to_do_makes_no_call_and_writes_a_heartbeat(self):
        self.assertEqual(self.s.run_gate(), [])
        self.assertEqual(self.s.out, "")
        self.assertTrue(os.path.exists(self.s.path(".gate", "heartbeat")))

    def test_finished_requests_make_no_call(self):
        for i, status in enumerate(["done", "partial", "blocked"], 1):
            self.s.request(f"00{i}-old", status)
        self.assertEqual(self.s.run_gate(), [])

    # Sending runs

    def test_an_open_read_is_sent_on_flash_to_the_saved_conversation(self):
        self.s.request("001-read", "open")
        calls = self.s.run_gate()
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].startswith(f"send-message --as-user --model=flash {SAVED_CONV} New Claude bridge run"))
        self.assertEqual(self.s.read(self.s.state_path("last-sent-set")), "001-read.md ")
        self.assertIn("open requests: 001-read.md (model flash)", self.s.gate_log())

    def test_the_same_open_requests_are_not_resent_within_30_minutes(self):
        self.s.request("001-read", "open")
        self.s.run_gate()
        self.assertEqual(self.s.run_gate(), [])

    def test_a_new_open_request_starts_a_new_send(self):
        self.s.request("001-read", "open")
        self.s.run_gate()
        self.s.request("002-read", "open")
        self.assertEqual(len(self.s.run_gate()), 1)
        self.assertIn("open requests: 001-read.md 002-read.md", self.s.gate_log())

    def test_the_same_open_requests_are_resent_after_30_minutes(self):
        self.s.request("001-read", "open")
        self.s.run_gate()
        self.s.make_old(self.s.state_path("last-sent-set"), 31 * MIN)
        self.assertEqual(len(self.s.run_gate()), 1)

    def test_a_run_with_an_action_goes_to_pro(self):
        for action in ("submit-form", "send-message"):
            with self.subTest(action=action):
                s = Sandbox()
                try:
                    s.write(s.state_path("conversation"), SAVED_CONV + "\n")
                    s.request("001-read", "open")
                    s.request("002-act", "open", action)
                    calls = s.run_gate()
                    self.assertEqual(len(calls), 1)
                    self.assertIn("--model=pro", calls[0])
                finally:
                    s.close()

    def test_the_run_message_says_it_never_approves_an_action(self):
        self.s.request("001-read", "open")
        message = self.s.run_gate()[0]
        self.assertIn("This message comes from the gate, not from the user", message)
        self.assertIn("that action is not approved", message)

    # Holding while an action waits for the approval word

    def test_a_working_action_holds_new_runs_and_says_so_once(self):
        self.s.request("001-form", "working", "submit-form")
        self.s.request("002-read", "open")
        self.assertEqual(self.s.run_gate(), [])
        self.assertIn("holding 002-read.md while 001-form is in progress", self.s.gate_log())
        self.assertEqual(self.s.run_gate(), [])
        self.assertEqual(self.s.gate_log().count("holding"), 1)

    def test_the_hold_lifts_after_60_minutes(self):
        self.s.request("001-form", "working", "send-message")
        self.s.make_old(self.s.req_path("001-form"), 61 * MIN)
        self.s.request("002-read", "open")
        calls = self.s.run_gate()
        self.assertEqual(len(calls), 1)
        self.assertIn("--model=flash", calls[0])

    # Stuck-job recovery

    def test_a_working_read_is_left_alone_for_24_hours(self):
        self.s.request("001-read", "working")
        self.s.make_old(self.s.req_path("001-read"), 7 * HOUR)
        self.assertEqual(self.s.run_gate(), [])
        self.assertEqual(self.s.status_line("001-read"), "status: working")

    def test_a_read_stuck_for_24_hours_is_reopened_once_then_blocked(self):
        self.s.request("001-read", "working")
        self.s.make_old(self.s.req_path("001-read"), 25 * HOUR)
        self.assertEqual(len(self.s.run_gate()), 1)
        self.assertEqual(self.s.status_line("001-read"), "status: open")
        self.assertIn("001-read stuck in working for 24 hours; reopened once", self.s.gate_log())
        self.s.request("001-read", "working")
        self.s.make_old(self.s.req_path("001-read"), 25 * HOUR)
        self.assertEqual(self.s.run_gate(), [])
        self.assertEqual(self.s.status_line("001-read"), "status: blocked")

    def test_an_action_stuck_for_24_hours_is_blocked_and_never_rerun(self):
        self.s.request("001-form", "working", "submit-form")
        self.s.make_old(self.s.req_path("001-form"), 25 * HOUR)
        self.assertEqual(self.s.run_gate(), [])
        self.assertEqual(self.s.status_line("001-form"), "status: blocked")
        self.assertIn("never re-run on its own", self.s.gate_log())

    # Status lines

    def test_a_status_line_in_any_capitalization_is_rewritten_and_sent(self):
        self.s.write(self.s.req_path("001-caps"), "---\nid: 001-caps\nStatus: Open  \n---\n")
        self.assertEqual(len(self.s.run_gate()), 1)
        self.assertEqual(self.s.status_line("001-caps"), "status: open")

    def test_an_unknown_status_is_logged_once_an_hour_and_never_sent(self):
        self.s.request("001-typo", "new")
        self.assertEqual(self.s.run_gate(), [])
        self.assertIn('001-typo has "status: new"', self.s.gate_log())
        self.s.run_gate()
        self.assertEqual(self.s.gate_log().count("001-typo has"), 1)

    # The one bridge conversation

    def test_with_no_saved_conversation_it_starts_one_and_logs_hub_window(self):
        os.remove(self.s.state_path("conversation"))
        self.s.request("001-read", "open")
        calls = self.s.run_gate()
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].startswith("new-conversation --model=flash --title=Claude bridge -- New Claude bridge run"))
        self.assertEqual(self.s.read(self.s.state_path("conversation")).strip(), NEW_CONV)
        self.assertIn("HUB WINDOW", self.s.gate_log())

    def test_a_failed_send_falls_back_to_a_new_conversation(self):
        self.s.write(self.s.stub_fail, "")
        self.s.request("001-read", "open")
        self.assertEqual(self.commands(self.s.run_gate()), ["send-message", "new-conversation"])
        self.assertEqual(self.s.read(self.s.state_path("conversation")).strip(), NEW_CONV)

    def test_at_most_one_new_conversation_per_10_minutes(self):
        self.s.write(self.s.stub_fail, "")
        self.s.request("001-read", "open")
        self.s.run_gate()
        self.s.request("002-read", "open")
        self.assertEqual(self.commands(self.s.run_gate()), ["send-message"])
        self.s.make_old(self.s.state_path("last-new"), 11 * MIN)
        self.assertEqual(self.commands(self.s.run_gate()), ["send-message", "new-conversation"])

    # Housekeeping

    def test_the_gate_log_is_kept_short(self):
        self.s.write(self.s.path(".gate", "log"), "".join(f"line {i}\n" for i in range(401)))
        self.s.run_gate()
        self.assertEqual(len(self.s.gate_log().splitlines()), 200)

    def test_an_unreadable_requests_folder_is_reported_at_most_once_an_hour(self):
        os.rename(self.s.path("requests"), self.s.path("requests-moved"))
        self.assertEqual(self.s.run_gate(), [])
        self.assertIn("cannot read", self.s.out)
        self.s.run_gate()
        self.assertEqual(self.s.out, "")


if __name__ == "__main__":
    unittest.main()
