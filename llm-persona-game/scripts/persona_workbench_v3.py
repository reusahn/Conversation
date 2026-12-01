"""Local free-text authoring/observation/retry workbench, synthetic mode only.

Run: python3 scripts/persona_workbench_v3.py [--port 8765]
Check: python3 scripts/persona_workbench_v3.py --check
No external model, persistence, participant collection or role classification.
The existing engine fixture requires exactly two people; its scenario cap is 2.
"""

import argparse
import json
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, HTTPServer

from replay_escape_v3 import audit
from run_escape_v3 import run_episode


HTML = '''<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>자유 인물 팀 · 탈출 진단</title><style>
body{font:17px/1.6 system-ui;max-width:960px;margin:32px auto;padding:0 20px;background:#f5f3ed;color:#192b31}
textarea{box-sizing:border-box;width:100%;min-height:145px;font:inherit;padding:12px}
button,select,input{font:inherit;padding:8px;margin:5px 0}button{cursor:pointer}
.notice,article,details{background:white;border:1px solid #bcc8ca;padding:16px;margin:16px 0}
.team{display:grid;grid-template-columns:1fr 1fr;gap:20px}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:14px}
@media(max-width:650px){.team{grid-template-columns:1fr}}
</style><h1>인물을 쓰고, 관찰하고, 다시 시도하기</h1>
<div class="notice"><strong>합성 진단 모드 · 실제 LLM 연결 없음</strong><br>
행동과 발언은 미리 작성된 경로입니다. 프로필을 수정해도 이 모드의 선택 정책은 바뀌지 않습니다.
재미·협력·성격 효과를 검증하는 화면이 아닙니다. 서버 메모리의 자료는 전체 세션 JSON으로 내려받아 보관하세요.</div>
<p>탈출 과제 하나 · 시나리오 최대 2명. 현재 엔진 진단은 두 인물이 모두 필요합니다.
직업·성향·관계·말투를 자유롭게 쓰세요. 인물 유형을 고르는 단계는 없습니다.</p>
<form id="editor"><div class="team"><label>인물 1 소개<textarea id="p1" required></textarea></label>
<label>인물 2 소개<textarea id="p2" required></textarea></label></div>
<label>출구 전원 <select id="power"><option value="true">통전</option><option value="false">정전</option></select></label>
<section id="revision" hidden><h2>관찰에서 다음 시도로</h2>
<label>수정 또는 재실행의 계기가 된 턴 <select id="cause"></select></label><br>
<label>관찰한 점과 다음 시도 이유<input id="reason" style="width:95%"></label>
<p>소개를 편집하거나 같은 설정으로 다시 실행할 수 있습니다. 연결된 재시도에서는 전원을 유지합니다.</p></section>
<button id="run">합성 경로 실행</button> <button type="button" id="fresh">새 비교 시작</button>
</form><p id="status" role="status"></p><button id="export">전체 세션 JSON 내려받기</button>
<p>빈 서버에서만 복구할 수 있습니다. JSON에는 자유 소개와 대화 원문이 포함됩니다.</p>
<label>전체 세션 복구 <input type="file" id="restore" accept="application/json,.json"></label>
<section id="observation" aria-label="대화와 엔진 관찰"></section>
<script>
let latest=null; const el=id=>document.getElementById(id);
function block(parent,label,value){const h=document.createElement('h3');h.textContent=label;
const p=document.createElement('pre');p.textContent=typeof value==='string'?value:JSON.stringify(value,null,2);parent.append(h,p)}
el('editor').onsubmit=async e=>{e.preventDefault();el('run').disabled=true;
try{const data={profiles:[el('p1').value,el('p2').value],powered:el('power').value==='true',
parent_id:latest?.episode.run_id||null,cause_turn_id:latest?el('cause').value:null,reason:el('reason').value};
const response=await fetch('/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
const result=await response.json();if(!response.ok)throw Error(result.error);showResult(result);
}catch(error){el('status').textContent=error.message}finally{el('run').disabled=false}};
function showResult(result){latest=result;
el('p1').value=result.episode.profiles.holder;el('p2').value=result.episode.profiles.partner;
el('power').value=String(result.episode.powered);
el('status').textContent='합성 '+result.episode.run_id+' · 엔진 종료: '+result.episode.status;
el('observation').replaceChildren();const revision=document.createElement('article');
block(revision,'시도 연결과 원문 변경',result.revision);el('observation').append(revision);el('cause').replaceChildren();
for(const turn of result.episode.turns){const detail=document.createElement('details');const summary=document.createElement('summary');
summary.textContent=turn.turn_id+' · 인물 '+(turn.actor==='holder'?'1':'2');detail.append(summary);
block(detail,'합성 발언',turn.response?.speech||'');block(detail,'엔진 판정',turn.event);
block(detail,'이전 상태',turn.before);block(detail,'이후 상태',turn.event?.after);el('observation').append(detail);
const option=document.createElement('option');option.value=turn.turn_id;option.textContent=turn.turn_id;el('cause').append(option)}
el('revision').hidden=false;el('power').disabled=true;el('reason').value='';
el('run').textContent='관찰을 연결해 수정·재실행';
}
el('fresh').onclick=()=>{latest=null;el('power').disabled=false;el('revision').hidden=true;
el('observation').replaceChildren();el('status').textContent='새 비교를 시작합니다. 소개는 유지됩니다.';el('run').textContent='합성 경로 실행'};
el('export').onclick=async()=>{try{const response=await fetch('/session');if(!response.ok)throw Error('내보내기 실패');
const session=await response.json();const a=document.createElement('a');const url=URL.createObjectURL(new Blob([JSON.stringify(session,null,2)],{type:'application/json'}));
a.href=url;a.download='persona-session.json';a.click();URL.revokeObjectURL(url)}catch(error){el('status').textContent=error.message}};
el('restore').onchange=async e=>{const file=e.target.files[0];if(!file)return;
el('run').disabled=true;try{const bundle=JSON.parse(await file.text());
const response=await fetch('/restore',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(bundle)});
const result=await response.json();if(!response.ok)throw Error(result.error);
if(result.latest)showResult(result.latest);el('status').textContent='세션 '+result.restored_count+'개 시도 복구 완료';
}catch(error){el('status').textContent=error.message}finally{el('run').disabled=false;e.target.value=''}};
</script></html>'''


class Workbench:
    def __init__(self):
        self.runs = {}

    def export_session(self):
        return {"format": "persona-workbench-session-v1", "runs": deepcopy(list(self.runs.values()))}

    def restore_session(self, bundle):
        if self.runs:
            raise ValueError("빈 서버에서만 복구할 수 있습니다. 기존 기록은 유지됩니다.")
        if set(bundle) != {"format", "runs"} or bundle["format"] != "persona-workbench-session-v1":
            raise ValueError("지원하는 전체 세션 형식이 아닙니다.")
        if not isinstance(bundle["runs"], list) or len(bundle["runs"]) > 50:
            raise ValueError("복구 세션은 최대 50개 시도를 지원합니다.")
        candidate = Workbench()
        try:
            for record in bundle["runs"]:
                episode, revision = record["episode"], record["revision"]
                expected = candidate.run({
                    "profiles": [episode["profiles"]["holder"], episode["profiles"]["partner"]],
                    "powered": episode["powered"], "parent_id": revision["parent_id"],
                    "cause_turn_id": revision["cause_turn_id"], "reason": revision["reason"]})
                # Exact JSON comparison preserves types, original text, events and all lineage metadata.
                if json.dumps(expected, sort_keys=True) != json.dumps(record, sort_keys=True):
                    raise ValueError("고정 합성 경로·원문·수정 연결과 복구 기록이 다릅니다.")
        except (KeyError, TypeError, AttributeError) as error:
            raise ValueError("세션의 필수 기록 구조를 확인하세요.") from error
        self.runs = candidate.runs  # Commit only after every record passes; no partial import.
        return {"restored_count": len(self.runs),
                "latest": deepcopy(next(reversed(self.runs.values()))) if self.runs else None}

    def run(self, payload):
        profiles = payload.get("profiles")
        if not isinstance(profiles, list) or len(profiles) != 2 or any(
            not isinstance(p, str) or not p.strip() for p in profiles
        ):
            raise ValueError("이 진단 과제에는 자유 소개 두 개가 필요합니다 (최대 2명).")
        if type(payload.get("powered")) is not bool:
            raise ValueError("출구 전원을 지정하세요.")
        parent_id = payload.get("parent_id")
        prior = self.runs.get(parent_id)
        if parent_id is not None:
            if prior is None:
                raise ValueError("이 서버 세션에 이전 기록이 없습니다.")
            if payload["powered"] != prior["episode"]["powered"]:
                raise ValueError("연결된 재시도는 전원을 유지하세요. 전원 변경은 새 비교로 시작하세요.")
            if payload.get("cause_turn_id") not in {t["turn_id"] for t in prior["episode"]["turns"]}:
                raise ValueError("이전 시도의 관찰 턴을 선택하세요.")
            if not isinstance(payload.get("reason"), str) or not payload["reason"].strip():
                raise ValueError("관찰과 다음 시도 이유를 남겨 주세요.")
        snapshot = dict(zip(("holder", "partner"), profiles))
        path = iter(audit(payload["powered"])["paths"][0]["events"])
        def scripted(_):
            return json.dumps({"speech": "미리 작성된 합성 경로의 발언입니다.",
                               "action": next(path)["action"]}, ensure_ascii=False)
        episode = run_episode(f"local-{len(self.runs)+1}", payload["powered"], snapshot,
                              scripted, evidence="synthetic")
        changes = [] if prior is None else [
            {"actor": actor, "before": prior["episode"]["profiles"][actor], "after": text}
            for actor, text in snapshot.items() if prior["episode"]["profiles"][actor] != text]
        result = {"episode": episode, "revision": {
            "parent_id": parent_id, "cause_turn_id": payload.get("cause_turn_id") if prior else None,
            "reason": payload.get("reason", "") if prior else "", "changes": changes,
            "same_profile_control": bool(prior and not changes)},
            "mode": "synthetic_fixed_path", "scenario_max_people": 2}
        self.runs[episode["run_id"]] = deepcopy(result)
        return result


def handler_for(workbench):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def respond(self, code, body, content_type):
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/session":
                self.respond(200, json.dumps(workbench.export_session(), ensure_ascii=False).encode(),
                             "application/json; charset=utf-8")
                return
            self.respond(200 if self.path == "/" else 404,
                         HTML.encode() if self.path == "/" else b"Not found", "text/html; charset=utf-8")

        def do_POST(self):
            if self.path not in ("/run", "/restore"):
                self.respond(404, b"{}", "application/json")
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= (5_000_000 if self.path == "/restore" else 100_000):
                    raise ValueError("요청 크기를 확인하세요.")
                payload = json.loads(self.rfile.read(size))
                if not isinstance(payload, dict):
                    raise ValueError("JSON 객체가 필요합니다.")
                result = workbench.run(payload) if self.path == "/run" else workbench.restore_session(payload)
                code = 200
            except (ValueError, TypeError) as error:
                result, code = {"error": str(error)}, 400
            self.respond(code, json.dumps(result, ensure_ascii=False).encode(), "application/json; charset=utf-8")
    return Handler


def check():
    from threading import Thread
    from urllib.request import Request, urlopen
    from urllib.error import HTTPError
    workbench = Workbench()
    server = HTTPServer(("127.0.0.1", 0), handler_for(workbench))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}"
    def post(payload, path="/run", base=None):
        request = Request((base or url) + path, json.dumps(payload).encode(), {"Content-Type": "application/json"})
        with urlopen(request) as response:
            return json.load(response)
    try:
        with urlopen(url) as response:
            assert "합성 진단 모드" in response.read().decode()
        payload = {"profiles": ["舞台技師。\n説明する。  ", '<script>alert("x")</script> 학생. 질문한다.'],
                   "powered": True, "parent_id": None}
        first = post(payload)
        original = deepcopy(first)
        payload.update(parent_id=first["episode"]["run_id"],
                       cause_turn_id=first["episode"]["turns"][1]["turn_id"], reason="이 장면을 보고 소개를 수정한다.")
        payload["profiles"][1] += " 상대의 설명을 기다린다."
        second = post(payload)
        assert len(second["revision"]["changes"]) == 1
        assert second["episode"]["profiles"]["partner"] == payload["profiles"][1]
        assert workbench.runs[first["episode"]["run_id"]] == original
        for turn in second["episode"]["turns"]:
            content = json.loads(turn["messages"][1]["content"])
            assert content["persona_text"] == second["episode"]["profiles"][turn["actor"]]
        assert second["episode"]["turns"][0]["before"] == first["episode"]["turns"][0]["before"]
        assert json.loads(second["episode"]["turns"][0]["messages"][1]["content"])["dialogue"] == []
        payload.update(parent_id=second["episode"]["run_id"],
                       cause_turn_id=second["episode"]["turns"][0]["turn_id"], reason="같은 설정 재실행 대조")
        third = post(payload)
        assert third["revision"]["same_profile_control"]
        rejected = []
        for case in ("over_capacity", "empty_profile", "unknown_parent", "unknown_turn", "power_changed", "no_reason"):
            bad = deepcopy(payload)
            if case == "over_capacity": bad["profiles"].append("세 번째 인물")
            elif case == "empty_profile": bad["profiles"][0] = " "
            elif case == "unknown_parent": bad["parent_id"] = "missing"
            elif case == "unknown_turn": bad["cause_turn_id"] = "missing"
            elif case == "power_changed": bad["powered"] = False
            else: bad["reason"] = ""
            try: post(bad)
            except HTTPError as error: assert error.code == 400; rejected.append(case)
            else: raise AssertionError(case)
        assert len(workbench.runs) == 3
        with urlopen(url + "/session") as response:
            bundle = json.load(response)
        assert bundle == workbench.export_session()
        restored = Workbench()
        other = HTTPServer(("127.0.0.1", 0), handler_for(restored))
        other_thread = Thread(target=other.serve_forever, daemon=True)
        other_thread.start()
        try:
            result = post(bundle, "/restore", f"http://127.0.0.1:{other.server_port}")
            assert result["restored_count"] == 3 and result["latest"] == third
            assert restored.export_session() == bundle
            branch = deepcopy(payload)
            branch.update(parent_id=first["episode"]["run_id"],
                          cause_turn_id=first["episode"]["turns"][0]["turn_id"], reason="최초 시도에서 별도 가지")
            continued = post(branch, base=f"http://127.0.0.1:{other.server_port}")
            assert continued["episode"]["run_id"] == "local-4"
            assert continued["revision"]["parent_id"] == "local-1"
        finally:
            other.shutdown()
            other_thread.join()
            other.server_close()
        restore_rejected = []
        for case in ("missing_parent", "cycle", "duplicate", "reordered", "event_changed",
                     "change_log_changed", "evidence_changed", "capacity_changed"):
            bad = deepcopy(bundle)
            if case == "missing_parent": bad["runs"][1]["revision"]["parent_id"] = "missing"
            elif case == "cycle": bad["runs"][1]["revision"]["parent_id"] = "local-2"
            elif case == "duplicate": bad["runs"].append(deepcopy(bad["runs"][0]))
            elif case == "reordered": bad["runs"].reverse()
            elif case == "event_changed": bad["runs"][1]["episode"]["turns"][0]["event"]["accepted"] = False
            elif case == "change_log_changed": bad["runs"][1]["revision"]["changes"] = []
            elif case == "evidence_changed": bad["runs"][1]["episode"]["evidence"] = "model"
            else: bad["runs"][1]["scenario_max_people"] = 3
            empty = Workbench()
            try: empty.restore_session(bad)
            except ValueError: restore_rejected.append(case)
            else: raise AssertionError(case)
            assert empty.runs == {}
        before = workbench.export_session()
        try: workbench.restore_session(bundle)
        except ValueError: restore_rejected.append("nonempty_server")
        else: raise AssertionError("Existing session overwritten")
        assert workbench.export_session() == before
        return {"evidence": "synthetic", "http_episodes": 3, "changed_profiles": 1,
                "same_profile_control": True, "rejected_checks": rejected,
                "http_restored_runs": 3, "continued_branch_id": "local-4",
                "restore_rejected_checks": restore_rejected,
                "browser_visual_check": False, "actual_model_calls": 0, "participants": 0}
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.check:
        print(json.dumps(check(), ensure_ascii=False, indent=2))
    else:
        server = HTTPServer(("127.0.0.1", args.port), handler_for(Workbench()))
        print(f"Synthetic workbench: http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()
