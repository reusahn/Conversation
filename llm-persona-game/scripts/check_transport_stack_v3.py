"""Reproducible synthetic checks of budget -> HTTP -> adapter -> engine.

Loopback HTTP and fake model only. Does not discover keys or call a live API.
Each turn creates a new transport and budget object with a separate wire file;
this is object recreation, not an operating-system restart. Evidence is private
and temporary. See daily/2026-12-04.md for unresolved-call review procedure.
"""
import base64
import http.client
import json
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from audit_provider_calls_v3 import audit_calls
from bind_escape_v3 import create, digest, execute, freeze, read
from openai_chat_adapter_v3 import ChatAdapter
from openai_http_transport_v3 import HTTPTransport, ProviderHTTPError
from persistent_call_budget_v3 import PersistentCallBudget
from replay_escape_v3 import VERSION, audit
import persistent_call_budget_v3 as budget_module


def check():
    requests, replies = [], []
    class Mock(BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            requests.append(body)
            status, raw = replies.pop(0)
            if status is None:
                self.connection.shutdown(2)
                self.connection.close()
                return
            self.send_response(status)
            self.send_header('x-request-id', f'mock-{len(requests)}')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
    server = ThreadingHTTPServer(('127.0.0.1', 0), Mock)
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    connection = lambda: http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=2)
    def plan_for(run_id, powered):
        return {'version': VERSION, 'evidence': 'synthetic', 'provider_config': {
            'provider': 'openai-chat-completions', 'model_snapshot': 'fake-snapshot',
            'generation': {'max_completion_tokens': 128}}, 'runs': [{
            'run_id': run_id, 'condition': 'fixture', 'powered': powered, 'max_attempts': 11,
            'profiles': {'holder': '舞台技師。\n説明する。  ', 'partner': '학생. 동료에게 질문한다.'}}]}
    def envelope(action, number=0, model='fake-snapshot'):
        return json.dumps({'id': f'fake-response-{number}', 'model': model,
            'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps({
                'speech': '합성 발언', 'action': action})}}]}, ensure_ascii=False).encode()
    class Rotating:
        def __init__(self, root, plan, cap, fail_sink=False):
            self.root, self.plan, self.cap = root, plan, cap
            self.fail_sink, self.instances = fail_sink, 0
        def __call__(self, body):
            self.instances += 1
            # Per-instance paths deliberately prevent call_index=1 collision.
            # A live execution must persist a unique allocation too.
            wire_path = self.root / f'wire-{self.instances:06d}.json'
            def retain(record):
                if self.fail_sink: raise OSError('synthetic wire storage failure')
                create(wire_path, record)
            http = HTTPTransport('fixture-only', retain, _connection=connection)
            return PersistentCallBudget(self.root/'budget', digest(self.plan), self.cap, http)(body)
    def blocked(fn):
        try: fn()
        except (RuntimeError, ValueError, OSError): return
        raise AssertionError('Expected blocked call')
    paths, turns, failures = [], 0, []
    try:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for powered in (True, False):
                for index, path in enumerate(audit(powered)['paths']):
                    run_id = f'path-{int(powered)}-{index}'
                    work = root/run_id
                    work.mkdir()
                    plan = plan_for(run_id, powered)
                    events = path['events']
                    for number, event in enumerate(events):
                        replies.append((200, envelope(event['action'], number)))
                    before = len(requests)
                    freeze(work/'run', plan)
                    rotating = Rotating(work, plan, len(events))
                    adapter = ChatAdapter(plan, run_id, work/'calls', rotating)
                    saved = execute(work/'run', plan, run_id, adapter)
                    receipts = [read(p) for p in (work/'calls').glob('*.receipt.json')]
                    report = audit_calls(plan, [saved['episode']], receipts)
                    assert saved['episode']['status'] == 'escaped'
                    assert report['turns_with_receipts'] == len(events) and report['usage_total'] is None
                    assert len(requests)-before == len(events) == rotating.instances
                    wires = sorted(work.glob('wire-*.json'))
                    assert len(wires) == len(events)
                    for number, wire_file in enumerate(wires, 1):
                        wire = read(wire_file)
                        slot = work/'budget'/f'{number:06d}'
                        assert read(slot/'reservation.json')['request_sha256'] == digest(wire['request_body'])
                        assert read(slot/'outcome.json') == {'outcome': 'returned'}
                        assert wire['call_index'] == 1  # Fresh HTTP object every turn.
                        assert wire['request_body'] == requests[before+number-1]
                        payload = json.loads(wire['request_body']['messages'][1]['content'])
                        assert payload['persona_text'] in plan['runs'][0]['profiles'].values()
                        assert json.loads(base64.b64decode(wire['raw_body_base64']))['model'] == 'fake-snapshot'
                    snapshot = len(requests)
                    assert execute(work/'run', plan, run_id, adapter) == saved
                    blocked(lambda: rotating({'synthetic': True}))
                    assert len(requests) == snapshot
                    paths.append({'powered': powered, 'turns': len(events)})
                    turns += len(events)
            for name in ('401', '429', '500', '302', 'disconnect', 'wire_storage', 'outcome_storage', 'snapshot'):
                work = root/name
                work.mkdir()
                plan = plan_for(name, True)
                freeze(work/'run', plan)
                rotating = Rotating(work, plan, 11, fail_sink=name=='wire_storage')
                adapter = ChatAdapter(plan, name, work/'calls', rotating)
                status = int(name) if name.isdigit() else None if name=='disconnect' else 200
                action = audit(True)['paths'][0]['events'][0]['action']
                raw = envelope(action, model='wrong-snapshot' if name=='snapshot' else 'fake-snapshot')
                replies.append((status, raw))
                before = len(requests)
                original_create = budget_module.create
                def fail_outcome(path, value):
                    if Path(path).name == 'outcome.json': raise OSError('synthetic outcome storage failure')
                    original_create(path, value)
                if name == 'outcome_storage':
                    with patch.object(budget_module, 'create', side_effect=fail_outcome):
                        blocked(lambda: execute(work/'run', plan, name, adapter))
                elif name=='disconnect':
                    saved = execute(work/'run', plan, name, adapter)
                    assert saved['episode']['status']=='infrastructure_error'
                else:
                    blocked(lambda: execute(work/'run', plan, name, adapter))
                assert len(requests)==before+1
                slot=work/'budget'/'000001'
                assert (slot/'reservation.json').exists()
                wire_file = work/'wire-000001.json'
                if name=='wire_storage': assert not wire_file.exists()
                else:
                    wire = read(wire_file)
                    assert wire['http_status'] == status
                    assert read(slot/'reservation.json')['request_sha256'] == digest(wire['request_body'])
                    if status is not None:
                        assert base64.b64decode(wire['raw_body_base64']) == raw
                if name=='outcome_storage': assert not (slot/'outcome.json').exists()
                elif name=='snapshot': assert read(slot/'outcome.json')=={'outcome':'returned'}
                else: assert read(slot/'outcome.json')['outcome']=='unresolved'
                if name=='snapshot':
                    assert len(list((work/'calls').glob('*.receipt.json')))==1
                if name=='disconnect':
                    assert execute(work/'run', plan, name, adapter)==saved
                else:
                    assert list((work/'run').glob('*.pending.json'))
                    assert not list((work/'run').glob('*.result.json'))
                    blocked(lambda: execute(work/'run', plan, name, adapter))
                # Snapshot mismatch is blocked by the run, not by the budget:
                # transport returned successfully, but adapter rejected metadata.
                if name!='snapshot': blocked(lambda: rotating({'synthetic': True}))
                assert len(requests)==before+1
                failures.append(name)
            assert not replies
        return {'evidence':'synthetic', 'legal_paths':len(paths), 'normal_turns':turns,
            'path_lengths':paths, 'rejected_or_interrupted':failures,
            'mock_http_requests':len(requests), 'actual_model_calls':0, 'participants':0}
    finally:
        server.shutdown()
        worker.join()
        server.server_close()


if __name__=='__main__':
    print(json.dumps(check(), ensure_ascii=False, indent=2))
