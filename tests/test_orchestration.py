import json
import unittest

from src.approval_gate import Approval, ApprovalGate, Risk, plan_until_gate
from src.handoff_contract import HandoffError, HandoffVerifier, sign_handoff
from src.mcp_server_reference import build_reference_server

SECRET = b"test-only-secret-not-used-anywhere"
ENVELOPE = {"task_id": "T-1", "from_agent": "planner", "to_agent": "builder",
            "action": "build", "payload": {"branch": "feat/example"}}


class HandoffContractTests(unittest.TestCase):
    def test_round_trip(self):
        signed = sign_handoff(ENVELOPE, SECRET, now=lambda: 1000, nonce="n1")
        v = HandoffVerifier(SECRET, now=lambda: 1010)
        self.assertEqual(v.verify(signed.body, str(signed.timestamp), signed.nonce, signed.signature), ENVELOPE)

    def test_tampered_body_rejected(self):
        signed = sign_handoff(ENVELOPE, SECRET, now=lambda: 1000, nonce="n1")
        v = HandoffVerifier(SECRET, now=lambda: 1000)
        with self.assertRaises(HandoffError):
            v.verify(signed.body.replace("build", "deploy"), "1000", "n1", signed.signature)

    def test_replay_rejected(self):
        signed = sign_handoff(ENVELOPE, SECRET, now=lambda: 1000, nonce="n1")
        v = HandoffVerifier(SECRET, now=lambda: 1000)
        v.verify(signed.body, "1000", "n1", signed.signature)
        with self.assertRaises(HandoffError):
            v.verify(signed.body, "1000", "n1", signed.signature)

    def test_stale_timestamp_rejected(self):
        signed = sign_handoff(ENVELOPE, SECRET, now=lambda: 1000, nonce="n1")
        v = HandoffVerifier(SECRET, now=lambda: 1000 + 301)
        with self.assertRaises(HandoffError):
            v.verify(signed.body, "1000", "n1", signed.signature)

    def test_missing_fields_and_secret(self):
        with self.assertRaises(HandoffError):
            sign_handoff({"task_id": "T-1"}, SECRET)
        with self.assertRaises(HandoffError):
            sign_handoff(ENVELOPE, b"")


class ApprovalGateTests(unittest.TestCase):
    def setUp(self):
        self.gate = ApprovalGate(owners=frozenset({"owner"}))

    def test_reversible_allowed(self):
        self.assertTrue(self.gate.check("a", "pr.open_draft", "repo#1").allowed)

    def test_forbidden_never_allowed(self):
        self.gate.record(Approval("git.force_push", "main", "owner", "owner_direct", "msg-1"))
        d = self.gate.check("a", "git.force_push", "main")
        self.assertFalse(d.allowed)
        self.assertEqual(d.risk, Risk.FORBIDDEN)

    def test_relay_is_not_approval(self):
        self.gate.record(Approval("pr.merge", "repo#1", "owner", "agent_relay", "msg-2"))
        self.assertFalse(self.gate.check("a", "pr.merge", "repo#1").allowed)

    def test_direct_approval_is_target_specific(self):
        self.gate.record(Approval("pr.merge", "repo#1", "owner", "owner_direct", "msg-3"))
        self.assertTrue(self.gate.check("a", "pr.merge", "repo#1").allowed)
        self.assertFalse(self.gate.check("a", "pr.merge", "repo#2").allowed)

    def test_unknown_action_fails_closed(self):
        self.assertFalse(self.gate.check("a", "something.new", "x").allowed)

    def test_plan_stops_at_gate(self):
        steps = [("branch.create", "b"), ("commit.create", "b"), ("pr.open_draft", "r#1"), ("pr.merge", "r#1")]
        self.assertEqual(len(plan_until_gate(self.gate, "a", steps)), 3)
        self.assertEqual(len(self.gate.audit_log), 4)


class McpServerTests(unittest.TestCase):
    def setUp(self):
        self.server = build_reference_server()

    def test_initialize_and_list(self):
        init = self.server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertIn("protocolVersion", init["result"])
        listed = self.server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = {t["name"] for t in listed["result"]["tools"]}
        self.assertEqual(names, {"repo_status", "merge_pull_request"})

    def test_call_ok(self):
        r = self.server.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                "params": {"name": "repo_status", "arguments": {"target": "demo"}}})
        self.assertFalse(r["result"]["isError"])
        self.assertTrue(json.loads(r["result"]["content"][0]["text"])["clean"])

    def test_gated_call_blocked_without_approval(self):
        r = self.server.handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                                "params": {"name": "merge_pull_request", "arguments": {"target": "demo#1"}}})
        self.assertTrue(r["result"]["isError"])
        self.assertIn("approval gate", r["result"]["content"][0]["text"])

    def test_validation_and_unknown_method(self):
        r = self.server.handle({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                                "params": {"name": "repo_status", "arguments": {}}})
        self.assertTrue(r["result"]["isError"])
        r = self.server.handle({"jsonrpc": "2.0", "id": 6, "method": "nope"})
        self.assertEqual(r["error"]["code"], -32601)


if __name__ == "__main__":
    unittest.main()
