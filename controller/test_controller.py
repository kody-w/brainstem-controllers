import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from climb_controller_agent import ClimbControllerAgent, sha


class TestTheControllerIsAFrame(unittest.TestCase):
    def setUp(self):
        self.c = ClimbControllerAgent(os.path.join(tempfile.mkdtemp(), "chain.json"))
        self.p = self.c.perform

    def chain(self):
        return self.c.load()

    def test_agent_shape(self):
        self.assertEqual(self.c.metadata["name"], "ClimbController")
        self.assertIn("parameters", self.c.metadata)
        self.assertIsInstance(self.p(action="status"), str)

    def test_hand_step_then_lock_then_one_call(self):
        self.p(action="by_hand", step="tidy", what="sort notes")
        self.p(action="lock", step="other", what="x")
        self.assertIn("still by hand: tidy", self.p(action="run"))
        self.p(action="lock", step="tidy", what="sort notes")
        self.assertIn("Done.", self.p(action="run"))

    def test_second_call_skips_and_adds_nothing(self):
        self.p(action="lock", step="a", what="one"); self.p(action="lock", step="b", what="two")
        self.p(action="run"); n = len(self.chain())
        self.assertIn("Ran 0, skipped 2", self.p(action="run"))
        self.assertIn("No new version", self.p(action="lock", step="a", what="one"))
        self.assertEqual(len(self.chain()), n)

    def test_mutation_history_replay_verify(self):
        self.p(action="lock", step="summary", what="five lines"); self.p(action="run")
        self.p(action="lock", step="summary", what="three lines")
        self.assertEqual(len(self.p(action="history").splitlines()), 2)
        self.assertIn("five lines", self.p(action="replay", version=1))
        self.assertIn("0 of 1 match. Prove again: summary", self.p(action="verify"))
        self.assertIn("Ran 1", self.p(action="run"))
        self.assertIn("Verified 1 of 1", self.p(action="verify"))

    def test_reopen_needs_reason(self):
        self.p(action="lock", step="a", what="x"); self.p(action="run"); n = len(self.chain())
        self.assertIn("needs a reason", self.p(action="reopen", step="a"))
        self.assertEqual(len(self.chain()), n)
        self.p(action="reopen", step="a", reason="left blank lines")
        self.assertIn("Ran 1", self.p(action="run"))

    def test_routine_stops_and_resumes(self):
        ok = [sys.executable, "-c", "pass"]
        self.p(action="lock", step="s", what="v1"); self.p(action="run"); self.p(action="lock", step="s", what="v2")
        steps = ["check load", "baseline", "verify", "run"]
        cmds = {"check load": ok, "baseline": ok}
        self.assertIn("Stopped at verify", self.p(action="routine", name="close", steps=steps, commands=cmds))
        self.p(action="run")
        self.assertIn("Ran: verify, run.", self.p(action="routine", name="close", steps=steps, commands=cmds))

    def test_unknown_step_fails_closed(self):
        self.assertIn("Stopped at nobody-wrote-this", self.p(action="routine", name="r", steps=["nobody-wrote-this"]))

    def test_one_unbroken_chain_and_tamper(self):
        self.p(action="lock", step="a", what="1"); self.p(action="run")
        C = self.chain()
        self.assertEqual(self.c.chain_ok(C), (True, len(C)))
        C[0]["actions"]["a"] = "changed"
        self.assertEqual(self.c.chain_ok(C), (False, 1))

    def test_sha(self):
        self.assertEqual(sha("abc")[:16], "ba7816bf8f01cfea")


class TestTheProofRecords(unittest.TestCase):
    def test_sealed_proof_chain_reverifies(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "records"))
        import verify_records
        bad = [n for n, ok in verify_records.checks() if not ok]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
