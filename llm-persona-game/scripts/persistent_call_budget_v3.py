"""Local, single-writer call reservations across transport instances/restarts.

Wrap HTTPTransport with PersistentCallBudget(root, identity, cap, transport).
identity should be the frozen plan SHA-256. Keep this directory with private
execution evidence. Never reset/delete it to resume an unresolved request.
This limits reserved attempts, not tokens, dollars or elapsed time. It is not
an adversarial/tamper-proof ledger or a power-loss durability guarantee.
"""
import json
from pathlib import Path
from bind_escape_v3 import create, digest, read


class PersistentCallBudget:
    def __init__(self, root, identity, cap, transport):
        if not isinstance(identity, str) or len(identity) != 64 or any(c not in '0123456789abcdef' for c in identity):
            raise ValueError('Frozen plan SHA-256 required')
        if type(cap) is not int or cap <= 0 or not callable(transport):
            raise ValueError('Positive integer cap and transport required')
        self.root, self.transport = Path(root), transport
        self.config = {'format': 'persona-call-budget-v1', 'identity': identity, 'cap': cap}
        self.root.mkdir(parents=True, exist_ok=True)
        with self._lock():
            config = self.root / 'budget.json'
            if config.exists():
                if read(config) != self.config:
                    raise ValueError('Frozen budget/identity differs')
            else:
                if any(p.name != 'active' for p in self.root.iterdir()):
                    raise RuntimeError('Nonempty directory without budget; reconcile manually')
                create(config, self.config)

    def _lock(self):
        from contextlib import contextmanager
        @contextmanager
        def locked():
            path = self.root / 'active'
            try: path.mkdir()
            except FileExistsError:
                raise RuntimeError('Writer active or interrupted; manual reconciliation required') from None
            try: yield
            finally: path.rmdir()
        return locked()

    def _slots(self):
        if read(self.root / 'budget.json') != self.config:
            raise ValueError('Frozen budget changed')
        entries = sorted(p for p in self.root.iterdir() if p.name not in ('budget.json', 'active'))
        if len(entries) > self.config['cap']:
            raise RuntimeError('Ledger exceeds cap')
        for number, path in enumerate(entries, 1):
            if path.name != f'{number:06d}' or not path.is_dir():
                raise RuntimeError('Unexpected ledger entry')
            reservation = read(path / 'reservation.json')
            if reservation.get('number') != number or reservation.get('identity') != self.config['identity']:
                raise ValueError('Reservation identity differs')
            outcome = path / 'outcome.json'
            if not outcome.exists() or read(outcome) != {'outcome': 'returned'}:
                raise RuntimeError('Unresolved reserved attempt; manual reconciliation required')
        return len(entries)

    def __call__(self, body):
        # Hash the complete JSON without changing any profile text.
        request_hash = digest(body)
        with self._lock():
            used = self._slots()
            if used >= self.config['cap']:
                raise RuntimeError('Persistent call cap exhausted before transport')
            slot = self.root / f'{used + 1:06d}'
            slot.mkdir()
            create(slot / 'reservation.json', {'number': used + 1,
                   'identity': self.config['identity'], 'request_sha256': request_hash})
            # A storage failure above prevents transmission. An empty/partial
            # reservation directory is retained and blocks later calls.
            try:
                result = self.transport(body)
            except Exception as error:
                create(slot / 'outcome.json', {'outcome': 'unresolved',
                       'error_type': type(error).__name__})
                raise
            create(slot / 'outcome.json', {'outcome': 'returned'})
            return result


def check():
    import os
    import subprocess
    import sys
    from copy import deepcopy
    from tempfile import TemporaryDirectory
    from unittest.mock import patch
    import persistent_call_budget_v3 as module
    from openai_chat_adapter_v3 import ChatAdapter
    from bind_escape_v3 import freeze, execute
    from audit_provider_calls_v3 import audit_calls
    from replay_escape_v3 import VERSION, audit
    identity, checks, calls = 'a' * 64, [], []
    body = {'messages': [{'role': 'user', 'content': '舞台技師。\n  학생.'}]}
    def transport(value):
        calls.append(deepcopy(value))
        return 'fixture-request', '{}'
    def rejected(fn, kinds=(RuntimeError, ValueError, OSError)):
        try: fn()
        except kinds: return
        raise AssertionError('Expected rejection')
    with TemporaryDirectory() as directory:
        root = Path(directory)
        ledger = root / 'restart'
        PersistentCallBudget(ledger, identity, 2, transport)(body)
        PersistentCallBudget(ledger, identity, 2, transport)(body)
        rejected(lambda: PersistentCallBudget(ledger, identity, 2, transport)(body))
        assert calls == [body, body]
        assert read(ledger/'000001/reservation.json')['request_sha256'] == digest(body)
        rejected(lambda: PersistentCallBudget(ledger, identity, 3, transport))
        rejected(lambda: PersistentCallBudget(ledger, 'b'*64, 2, transport))
        checks.append('new instances preserve two reservations; third call and budget/identity changes blocked')
        before = len(calls)
        def timeout(value):
            calls.append(deepcopy(value))
            raise TimeoutError('synthetic')
        ledger = root / 'unknown'
        rejected(lambda: PersistentCallBudget(ledger, identity, 2, timeout)(body))
        rejected(lambda: PersistentCallBudget(ledger, identity, 2, transport)(body))
        assert len(calls) == before + 1
        checks.append('timeout consumes one slot and blocks later transmission despite remaining cap')
        ledger = root / 'storage'
        budget = module.PersistentCallBudget(ledger, identity, 2, transport)
        before = len(calls)
        with patch.object(module, 'create', side_effect=OSError('synthetic write failure')):
            rejected(lambda: budget(body))
        rejected(lambda: module.PersistentCallBudget(ledger, identity, 2, transport)(body))
        assert len(calls) == before
        checks.append('reservation write failure transmits nothing and incomplete slot remains blocking')
        ledger = root / 'after-return'
        budget = module.PersistentCallBudget(ledger, identity, 2, transport)
        original_create = module.create
        def fail_outcome(path, value):
            if Path(path).name == 'outcome.json':
                raise OSError('synthetic outcome write failure')
            original_create(path, value)
        before = len(calls)
        with patch.object(module, 'create', side_effect=fail_outcome):
            rejected(lambda: budget(body))
        rejected(lambda: module.PersistentCallBudget(ledger, identity, 2, transport)(body))
        assert len(calls) == before + 1
        checks.append('outcome write failure after return keeps reservation and blocks second transmission')
        # A real child process exits inside the fake transport, leaving active
        # and a reservation on disk. No network or credential is involved.
        ledger = root / 'crash'
        result = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--crash', str(ledger)],
                                capture_output=True)
        assert result.returncode == 7
        assert (ledger/'active').is_dir() and (ledger/'000001/reservation.json').exists()
        assert (ledger/'transmitted.fixture').read_text() == 'synthetic'
        rejected(lambda: PersistentCallBudget(ledger, identity, 2, transport))
        checks.append('child process interruption leaves lock and reservation; restart blocked without stale-lock cleanup')
        plan = {'version': VERSION, 'evidence': 'synthetic', 'provider_config': {
            'provider': 'openai-chat-completions', 'model_snapshot': 'fake-snapshot',
            'generation': {'max_completion_tokens': 128}}, 'runs': [{
            'run_id': 'budget-fixture', 'condition': 'fixture', 'powered': True,
            'max_attempts': 11, 'profiles': {'holder': '技師。\n説明する。  ', 'partner': '학생. 질문한다.'}}]}
        events = iter(audit(True)['paths'][0]['events'])
        wire = []
        def envelopes(value):
            wire.append(deepcopy(value))
            return f'req-{len(wire)}', json.dumps({'id': f'res-{len(wire)}', 'model': 'fake-snapshot',
                'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps({
                    'speech': '합성', 'action': next(events)['action']})}}]})
        freeze(root/'run', plan)
        budget = PersistentCallBudget(root/'episode-budget', digest(plan), 7, envelopes)
        adapter = ChatAdapter(plan, 'budget-fixture', root/'receipts', budget)
        saved = execute(root/'run', plan, 'budget-fixture', adapter)
        receipts = [read(p) for p in (root/'receipts').glob('*.receipt.json')]
        report = audit_calls(plan, [saved['episode']], receipts)
        assert saved['episode']['status'] == 'escaped' and report['turns_with_receipts'] == 7
        assert report['usage_total'] is None
        assert execute(root/'run', plan, 'budget-fixture', adapter) == saved and len(wire) == 7
        rejected(lambda: PersistentCallBudget(root/'episode-budget', digest(plan), 7, envelopes)(body))
        assert len(wire) == 7
        checks.append('seven-turn adapter/engine/audit agree; cached replay and restarted exhausted budget add zero calls')
    return {'evidence': 'synthetic', 'checks': checks, 'actual_model_calls': 0, 'participants': 0}


if __name__ == '__main__':
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == '--crash':
        import os
        root = Path(sys.argv[2])
        def crash(_):
            (root/'transmitted.fixture').write_text('synthetic')
            os._exit(7)
        PersistentCallBudget(root, 'a'*64, 2, crash)({'synthetic': True})
    else:
        print(json.dumps(check(), ensure_ascii=False, indent=2))
