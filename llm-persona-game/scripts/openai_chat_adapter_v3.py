"""Transport-injected, non-streaming OpenAI Chat Completions adapter.

No HTTP client, credentials, live model selection or automatic retry is supplied.
transport(body) returns (x_request_id, raw_response_json_text), or raises a
TimeoutError/ConnectionError. Use with bind_escape_v3.execute. Evidence files
contain private prompts: retain separately from public research logs.
Official mappings checked 2026-11-29; see that day's research log.
"""

import hashlib
import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_provider_calls_v3 import audit_calls
from bind_escape_v3 import create, digest, execute, freeze, read
from replay_escape_v3 import VERSION, audit


class ChatAdapter:
    def __init__(self, plan, run_id, evidence_dir, transport, *, fault=None):
        self.plan, self.run_id = deepcopy(plan), run_id
        self.config = self.plan["provider_config"]
        if self.config["provider"] != "openai-chat-completions":
            raise ValueError("Explicit provider mapping required")
        generation = self.config["generation"]
        if set(generation) - {"max_completion_tokens", "temperature"}:
            raise ValueError("Unsupported generation setting")
        if type(generation.get("max_completion_tokens")) is not int or generation["max_completion_tokens"] <= 0:
            raise ValueError("Positive completion token budget required")
        if "temperature" in generation and (type(generation["temperature"]) not in (int, float)
                                            or not 0 <= generation["temperature"] <= 2):
            raise ValueError("Invalid temperature")
        digest(self.plan)
        self.root = Path(evidence_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self.transport, self.fault, self.number = transport, fault, 0

    def __call__(self, messages):
        self.number += 1
        turn_id = f"{self.run_id}:{self.number}"
        path = self.root / (hashlib.sha256(turn_id.encode()).hexdigest() + ".json")
        if path.exists():
            raise RuntimeError("Existing call evidence; reconcile before another call")
        body = {"model": self.config["model_snapshot"], "messages": deepcopy(messages),
                "stream": False, **self.config["generation"]}
        receipt = {"turn_id": turn_id, "evidence": self.plan["evidence"],
                   "plan_sha256": digest(self.plan),
                   "request_sha256": digest({"messages": messages, "config": self.config}),
                   "provider_request_id": None, "response_id": None,
                   "outcome": "unknown", "raw_response": None,
                   "reported_model": None, "usage": None}
        try:
            request_id, raw_envelope = self.transport(deepcopy(body))
        except (TimeoutError, ConnectionError) as error:
            create(path, {"request_body": body, "transport_error": type(error).__name__,
                          "raw_envelope": None, "receipt": receipt})
            raise
        if self.fault == "before_save":
            raise RuntimeError("Synthetic interruption before envelope save")
        # Preserve the envelope before parsing or returning any game action.
        create(path, {"request_body": body, "provider_request_id": request_id,
                      "raw_envelope": raw_envelope})
        if self.fault == "after_save":
            raise RuntimeError("Synthetic interruption after envelope save")
        envelope = json.loads(raw_envelope)
        if len(envelope["choices"]) != 1:
            raise ValueError("Exactly one text completion required")
        choice = envelope["choices"][0]
        if choice["finish_reason"] != "stop" or choice["message"].get("refusal"):
            raise ValueError("Non-stop or refusal retained for reconciliation, no action returned")
        raw = choice["message"]["content"]
        if not isinstance(raw, str):
            raise ValueError("Text content required")
        usage = envelope.get("usage")
        receipt.update(provider_request_id=request_id, response_id=envelope["id"], outcome="returned",
                       raw_response=raw, reported_model=envelope["model"],
                       usage=None if usage is None else {
                           "input_tokens": usage["prompt_tokens"], "output_tokens": usage["completion_tokens"]})
        # A separate exclusive file avoids rewriting the retained raw envelope.
        create(path.with_suffix(".receipt.json"), receipt)
        if not request_id or not envelope["id"] or envelope["model"] != self.config["model_snapshot"]:
            raise ValueError("Missing identifiers or snapshot mismatch; evidence retained")
        return raw


def check():
    plan = {"version": VERSION, "evidence": "synthetic", "provider_config": {
        "provider": "openai-chat-completions", "model_snapshot": "fake-snapshot",
        "generation": {"max_completion_tokens": 128}}, "runs": [{
        "run_id": "fixture", "condition": "fixture", "powered": True, "max_attempts": 11,
        "profiles": {"holder": "舞台技師。\n説明する。  ", "partner": "학생. 질문한다."}}]}
    checks, calls = [], []
    def transport(body):
        calls.append(deepcopy(body))
        return f"req-{len(calls)}", json.dumps({"id": f"chatcmpl-{len(calls)}",
            "model": "fake-snapshot", "choices": [{"finish_reason": "stop", "message": {
                "content": json.dumps({"speech": "", "action": next(events)["action"]})}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2}})
    with TemporaryDirectory() as directory:
        root = Path(directory)
        freeze(root / "run", plan)
        events = iter(audit(True)["paths"][0]["events"])
        adapter = ChatAdapter(plan, "fixture", root / "calls", transport)
        saved = execute(root / "run", plan, "fixture", adapter)
        receipts = [read(p) for p in (root / "calls").glob("*.receipt.json")]
        result = audit_calls(plan, [saved["episode"]], receipts)
        assert result["turns_with_receipts"] == 7 and result["usage_total"] == {
            "input_tokens": 70, "output_tokens": 14}
        for request, turn in zip(calls, saved["episode"]["turns"]):
            assert request["messages"] == turn["messages"]
            assert set(request) == {"model", "messages", "stream", "max_completion_tokens"}
        assert execute(root / "run", plan, "fixture", adapter) == saved and len(calls) == 7
        checks.append("seven-turn episode, receipts and wire bodies agree; cached result adds no calls")
        for fault in ("before_save", "after_save"):
            target = root / fault
            freeze(target / "run", plan)
            events = iter(audit(True)["paths"][0]["events"])
            broken = ChatAdapter(plan, "fixture", target / "calls", transport, fault=fault)
            try:
                execute(target / "run", plan, "fixture", broken)
            except RuntimeError:
                pass
            else:
                raise AssertionError(fault)
            before = len(calls)
            try:
                execute(target / "run", plan, "fixture", broken)
            except RuntimeError:
                pass
            else:
                raise AssertionError("Unresolved execution called again")
            assert len(calls) == before
            assert len(list((target / "calls").glob("*.json"))) == (fault == "after_save")
            checks.append(fault + ": pending blocks retry; envelope presence verified")
        target = root / "timeout"
        freeze(target / "run", plan)
        def timeout(_):
            raise TimeoutError()
        stopped = execute(target / "run", plan, "fixture",
                          ChatAdapter(plan, "fixture", target / "calls", timeout))
        receipt = read(next((target / "calls").glob("*.json")))["receipt"]
        result = audit_calls(plan, [stopped["episode"]], [receipt])
        assert result["outcomes"]["unknown"] == 1 and result["usage_total"] is None
        checks.append("timeout preserves unknown outcome and unknown usage")
        target = root / "length"
        freeze(target / "run", plan)
        def truncated(_):
            return "req-length", json.dumps({"choices": [{"finish_reason": "length",
                "message": {"content": '{"speech":"","action":"prepare_holder_exit"}'}}]})
        try:
            execute(target / "run", plan, "fixture",
                    ChatAdapter(plan, "fixture", target / "calls", truncated))
        except ValueError:
            pass
        else:
            raise AssertionError("Truncated completion became game action")
        assert len(list((target / "calls").glob("*.json"))) == 1
        assert not list((target / "run").glob("*.result.json"))
        checks.append("length finish retained and blocked before action")
    return {"evidence": "synthetic", "checks": checks,
            "normal_episode_turns": 7, "actual_model_calls": 0, "participants": 0}


if __name__ == "__main__":
    print(json.dumps(check(), ensure_ascii=False, indent=2))
