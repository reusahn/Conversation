"""One-attempt HTTPS transport for the existing ChatAdapter.

Use HTTPTransport(api_key, retain, timeout_seconds=30, max_calls=11).
retain(record) must durably save private evidence and must raise on failure.
No key discovery, live CLI, automatic retries, redirects or model defaults.
Running this module performs local mock-HTTP checks only.
"""

import base64
import http.client
import json
import math
from copy import deepcopy


class ProviderHTTPError(RuntimeError):
    def __init__(self, status, request_id):
        super().__init__(f"Provider HTTP status {status}; response retained, no retry")
        self.status, self.request_id = status, request_id


class HTTPTransport:
    def __init__(self, api_key, retain, *, timeout_seconds=30, max_calls=11, _connection=None):
        if not isinstance(api_key, str) or not api_key.strip() or any(c in api_key for c in "\r\n"):
            raise ValueError("Explicit server-side bearer credential required")
        if type(timeout_seconds) not in (int, float) or not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("Positive finite socket timeout required")
        if type(max_calls) is not int or max_calls <= 0 or not callable(retain):
            raise ValueError("Positive call cap and evidence sink required")
        self.key, self.retain = api_key, retain
        self.timeout, self.cap, self.calls = timeout_seconds, max_calls, 0
        # Injection is for isolated mock tests; production endpoint is fixed.
        self.connection = _connection or (lambda: http.client.HTTPSConnection(
            "api.openai.com", timeout=self.timeout))

    def __call__(self, body):
        if self.calls >= self.cap:
            raise RuntimeError("Transport call cap reached before another request")
        encoded = json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.calls += 1
        record = {"call_index": self.calls, "request_body": deepcopy(body),
                  "socket_timeout_seconds": self.timeout, "http_status": None,
                  "provider_request_id": None, "raw_body_base64": None, "transport_error": None}
        connection, network_error = None, None
        try:
            connection = self.connection()
            connection.request("POST", "/v1/chat/completions", body=encoded, headers={
                "Authorization": "Bearer " + self.key, "Content-Type": "application/json"})
            response = connection.getresponse()
            record["http_status"] = response.status
            record["provider_request_id"] = response.getheader("x-request-id")
            raw = response.read()
            record["raw_body_base64"] = base64.b64encode(raw).decode("ascii")
        except (OSError, http.client.HTTPException) as error:
            network_error = error
            record["transport_error"] = type(error).__name__
        finally:
            if connection is not None:
                connection.close()
        # Intentionally outside the network exception handler. Disk failure
        # must not become a timeout/connection failure in the game runner.
        self.retain(record)
        if network_error is not None:
            if isinstance(network_error, TimeoutError):
                raise TimeoutError("Provider handling unknown; evidence retained") from None
            raise ConnectionError("Provider handling unknown; evidence retained") from None
        if record["http_status"] != 200:
            raise ProviderHTTPError(record["http_status"], record["provider_request_id"])
        return record["provider_request_id"], raw.decode("utf-8")


def check():
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from bind_escape_v3 import create, execute, freeze, read
    from openai_chat_adapter_v3 import ChatAdapter
    from audit_provider_calls_v3 import audit_calls
    from replay_escape_v3 import VERSION, audit
    requests, retained, replies = [], [], []
    class Mock(BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def do_POST(self):
            requests.append({"path": self.path, "body": json.loads(self.rfile.read(
                int(self.headers["Content-Length"]))), "auth_matches":
                self.headers["Authorization"] == "Bearer fixture-only"})
            reply = replies.pop(0)
            if reply is None:
                self.connection.shutdown(2)
                self.connection.close()
                return
            status, raw = reply
            self.send_response(status)
            self.send_header("x-request-id", f"mock-{len(requests)}")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Mock)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    factory = lambda: http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=2)
    body = {"model": "fake-snapshot", "messages": [{"role": "user", "content": "原文\n  "}],
            "max_completion_tokens": 128, "stream": False}
    checks = []
    try:
        transport = HTTPTransport("fixture-only", retained.append, max_calls=1, _connection=factory)
        replies.append((200, b'{"id":"fixture"}'))
        request_id, raw = transport(body)
        assert request_id == "mock-1" and json.loads(raw)["id"] == "fixture"
        assert requests[-1]["body"] == body and requests[-1]["path"] == "/v1/chat/completions"
        assert requests[-1]["auth_matches"]
        assert base64.b64decode(retained[-1]["raw_body_base64"]) == b'{"id":"fixture"}'
        assert "fixture-only" not in json.dumps(retained)
        before = len(requests)
        try: transport(body)
        except RuntimeError: pass
        else: raise AssertionError("Call cap ignored")
        assert len(requests) == before
        checks.append("wire JSON/auth and response bytes retained; cap prevents next request")
        for status in (401, 429, 500, 302):
            transport = HTTPTransport("fixture-only", retained.append, _connection=factory)
            replies.append((status, b'{"error":{"message":"synthetic"}}'))
            before = len(requests)
            try: transport(body)
            except ProviderHTTPError as error: assert error.status == status
            else: raise AssertionError(status)
            assert len(requests) == before + 1 and retained[-1]["http_status"] == status
        checks.append("401/429/500/302 retained with no retry or redirect")
        replies.append(None)
        try: HTTPTransport("fixture-only", retained.append, _connection=factory)(body)
        except ConnectionError: pass
        else: raise AssertionError("Disconnect not classified")
        assert retained[-1]["transport_error"] and retained[-1]["raw_body_base64"] is None
        checks.append("mock connection close remains unknown")
        class TimeoutConnection:
            def request(self, *args, **kwargs): raise TimeoutError()
            def close(self): pass
        try: HTTPTransport("fixture-only", retained.append, _connection=TimeoutConnection)(body)
        except TimeoutError: pass
        else: raise AssertionError("Timeout not classified")
        assert retained[-1]["http_status"] is None
        checks.append("injected socket timeout retained as unknown")
        def failed_sink(_): raise OSError("synthetic disk failure")
        replies.append((200, b'{}'))
        try: HTTPTransport("fixture-only", failed_sink, _connection=factory)(body)
        except OSError as error: assert not isinstance(error, ConnectionError)
        else: raise AssertionError("Sink failure hidden")
        checks.append("evidence sink failure propagates as storage failure")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan = {"version": VERSION, "evidence": "synthetic", "provider_config": {
                "provider": "openai-chat-completions", "model_snapshot": "fake-snapshot",
                "generation": {"max_completion_tokens": 128}}, "runs": [{
                "run_id": "http-fixture", "condition": "fixture", "powered": True,
                "max_attempts": 11, "profiles": {"holder": "技師。\n説明する。  ", "partner": "학생. 질문한다."}}]}
            for number, event in enumerate(audit(True)["paths"][0]["events"]):
                replies.append((200, json.dumps({"id": f"response-{number}", "model": "fake-snapshot",
                    "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(
                        {"speech": "합성 발언", "action": event["action"]})}}]}).encode()))
            def sink(record): create(root / f'wire-{record["call_index"]}.json', record)
            transport = HTTPTransport("fixture-only", sink, max_calls=11, _connection=factory)
            freeze(root / "run", plan)
            adapter = ChatAdapter(plan, "http-fixture", root / "calls", transport)
            saved = execute(root / "run", plan, "http-fixture", adapter)
            receipts = [read(p) for p in (root / "calls").glob("*.receipt.json")]
            report = audit_calls(plan, [saved["episode"]], receipts)
            assert report["turns_with_receipts"] == 7 and saved["episode"]["status"] == "escaped"
            assert report["usage_total"] is None  # Mock deliberately reports no usage.
            before = len(requests)
            assert execute(root / "run", plan, "http-fixture", adapter) == saved
            assert len(requests) == before
        checks.append("seven-turn mock HTTP -> adapter -> engine -> audit; cached result sends nothing")
        for failure in ("http", "storage", "timeout"):
            with TemporaryDirectory() as directory:
                root = Path(directory)
                freeze(root / "run", plan)
                if failure == "http":
                    replies.append((401, b'{"error":{"message":"synthetic"}}'))
                elif failure == "storage":
                    replies.append((200, b'{}'))
                sink = failed_sink if failure == "storage" else retained.append
                transport = HTTPTransport("fixture-only", sink,
                    _connection=TimeoutConnection if failure == "timeout" else factory)
                adapter = ChatAdapter(plan, "http-fixture", root / "calls", transport)
                if failure == "timeout":
                    saved = execute(root / "run", plan, "http-fixture", adapter)
                    assert saved["episode"]["status"] == "infrastructure_error"
                else:
                    try: execute(root / "run", plan, "http-fixture", adapter)
                    except ProviderHTTPError:
                        assert failure == "http"
                    except OSError:
                        assert failure == "storage"
                    else: raise AssertionError("Failure became a game result")
                    assert len(list((root / "run").glob("*.pending.json"))) == 1
                    assert not list((root / "run").glob("*.result.json"))
                before, calls = len(requests), transport.calls
                try:
                    cached = execute(root / "run", plan, "http-fixture", adapter)
                    assert failure == "timeout" and cached == saved
                except RuntimeError:
                    assert failure != "timeout"
                assert len(requests) == before and transport.calls == calls
        checks.append("HTTP/storage errors leave pending; timeout caches infrastructure error; no repeat calls")
        return {"evidence": "synthetic", "checks": checks, "mock_http_requests": len(requests),
                "actual_model_calls": 0, "participants": 0}
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


if __name__ == "__main__":
    print(json.dumps(check(), ensure_ascii=False, indent=2))
