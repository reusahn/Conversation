# 최소 실모델 진단 명세 v1 · 2026-12-05

상태: **BLOCKED — 명세·오프라인 구성 검사만 완료, 실모델 실행 전**.

이 문서는 자유 작성형 두 인물의 탈출 과제에서 실제 공급자 응답과 엔진 판정·호출 증거가 연결되는지 확인할 단일 진단 계획이다. 일반 게임의 인원 상한이나 자유 저작을 고정 역할로 대체하지 않는다. 아래 소개는 이번 명세를 위해 연구자가 작성한 합성 입력이고 인물 선택 메뉴가 아니다. 조건 간 효과·성격 타당성·재미·학습·재도전 경험의 실험이 아니다. 관계 문구 조작과 동일 설정 반복은 이 연결 진단 이후 별도 계획에서 수행한다.

## 필요한 공식 원문과 선택

확인일 2026-12-05. API 사양·가격만 확인했으며 새 학술적 효과 주장은 추가하지 않았다.

- [GPT-5.4 mini 모델 문서](https://developers.openai.com/api/docs/models/gpt-5.4-mini): `gpt-5.4-mini-2026-03-17` 스냅샷, Chat Completions 지원, reasoning effort 기본 none을 확인했다. 기존 어댑터와 연결할 후보로 선택했으며 이 모델의 게임 적합성을 검증했다는 뜻은 아니다.
- [Chat Completions 생성](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create): `max_completion_tokens`는 가시 출력과 추론 토큰을 포함한 출력 상한이다. 이를 입력 토큰 제한으로 사용하지 않는다.
- [표준 가격](https://developers.openai.com/api/docs/pricing?latest-pricing=standard&latest-pricing-expanded=true&site_locale=en)과 모델 문서: 일반 텍스트 입력 $0.75, 출력 $4.50 / 100만 토큰을 계산에 사용한다. 캐시 할인·Batch·Flex·지역 전용 엔드포인트를 적용하지 않는다. 실행 전 가격·폐기 상태를 재확인하고 바뀌면 명세를 개정한다.
- [GPT-4.1 mini 문서](https://developers.openai.com/api/docs/models/gpt-4.1-mini) 및 [폐기 일정](https://developers.openai.com/api/docs/deprecations)에서 Deprecated 표기를 확인했다. 이는 현재 즉시 호출 불가라는 뜻으로 확대하지 않는다. 신규 진단의 후보는 위 GPT-5.4 mini로 고정하고 실패 시 자동 대체하지 않는다.

## 실행 예정 계획

다음 JSON은 실제 모델 실행에 사용할 예정인 계획이다. `evidence: model`은 예정 실행의 종류이며 실행 결과가 있다는 표기가 아니다. 아직 결과 파일·실제 호출은 없다.

```json
{
  "plan": {
    "version": "escape-gate-resource-v3",
    "evidence": "model",
    "provider_config": {
      "provider": "openai-chat-completions",
      "model_snapshot": "gpt-5.4-mini-2026-03-17",
      "generation": {"max_completion_tokens": 256}
    },
    "runs": [{
      "run_id": "live-diagnostic-v1-001",
      "condition": "integration-only",
      "powered": true,
      "max_attempts": 11,
      "profiles": {
        "holder": "야간 설치 기사. 장치를 만지기 전에 동료에게 이유를 설명한다. 모르는 부분은 모른다고 말한다. 함께 일한 학생의 질문을 끝까지 듣는다.",
        "partner": "설치 기사와 함께 일했던 학생. 직함보다 근거를 중시한다. 궁금하면 질문하고, 동료가 제안한 방법도 세계의 정보와 대조한다."
      }
    }]
  },
  "limits": {
    "reserved_calls": 11,
    "input_tokens_per_request": 8192,
    "output_tokens_per_request": 256,
    "socket_timeout_seconds": 30,
    "proposed_token_charge_ceiling_usd": "0.10"
  },
  "price_usd_per_million": {"input": "0.75", "output": "4.50"},
  "gates": {
    "whole_request_input_token_guard": "unimplemented",
    "persistent_unique_wire_paths": "unverified_for_live_execution",
    "private_evidence_root": "unconfigured",
    "server_credentials_and_model_access": "not_checked"
  }
}
```

기존 구현의 `observe_escape_v3.messages`를 그대로 사용한다. 세계·규칙·행동별 즉시 결과가 공개되는 완전 정보 진단 조건이다. 두 소개는 원문 그대로 전달하고 holder·partner는 자원·권한 위치로만 쓴다. 한국어 메시지, 일반 텍스트 입력·출력, 비스트리밍 `POST https://api.openai.com/v1/chat/completions`로 한정한다.

어댑터가 전송하는 생성 설정은 `max_completion_tokens: 256` 하나다. temperature·top_p·seed·reasoning_effort·tools·response_format은 보내지 않는다. 문서의 reasoning 기본 none에 의존한다는 점을 기록하며 명시적으로 요청한 값이라고 쓰지 않는다. 실제 매개변수 수용 여부와 응답 모델 식별자는 첫 실제 응답에서 확인해야 한다. 별도 Responses API나 다른 스냅샷으로 자동 전환하지 않는다.

## 호출·토큰·비용의 한계

최대 11회는 **예약된 시도 수**다. 형식 오류·불법 행동도 기존 실행기의 시도 예산에서 소비되고, 시간 초과·처리 불명 요청의 예약을 환급하지 않는다. 저장 실패나 어댑터의 메타데이터 거부로 생긴 pending은 재전송하지 않는다. 기존 [수동 대조 절차](../daily/2026-12-04.md#미해결-요청의-수동-대조-명세)를 따른다.

각 요청의 전체 입력(시스템 지침·소개·세계·규칙·행동 후보·누적 대화·메시지 형식 비용 포함)이 8,192토큰 이하이고 출력이 256토큰 이하라는 조건에서, 할인 없는 표준 텍스트 단가의 산술 상한은 다음과 같다.

`11 × (8192 × 0.75 + 256 × 4.50) / 1,000,000 = $0.080256`

전체 입력 예산 90,112토큰, 출력 예산 2,816토큰이다. $0.10은 이 진단의 제안된 토큰 요금 한도다. 실제 사용량·지출·청구 상한이 검증됐다는 뜻이 아니다. 세금·기타 계정 사용·다른 서비스 비용까지 포함한 계정 청구 한도를 주장하지 않는다.

**현재 전체 입력 토큰 계수·전송 전 거부가 구현되지 않아 위 조건을 보장하지 못한다.** 글자 수·UTF-8 바이트 수·모델 문맥 창 크기를 입력 토큰 측정값으로 대체하지 않는다. 첫 요청이 짧아 보여도 이후 누적 대화 요청의 길이는 달라질 수 있다. 초과 시 몰래 소개·대화를 자르거나 요약하지 않고 해당 진단을 중단하도록 구현·검증해야 한다. 모델별 계수법의 한계와 메시지 부가 비용까지 기록하고 보수적 상한을 정당화해야 한다. 로컬 추정치만 있다면 정확한 공급자 계수라고 부르지 않는다.

현재 HTTP 소켓 제한 30초는 개별 블로킹 작업의 제한이다. 전체 진단의 벽시계 시간 제한으로 보고하지 않는다. 현재 명세는 총 경과 시간 상한을 보장하지 않는다.

## 비공개 실행 증거와 준비 상태

실행자는 저장소 밖의 영속 비공개 절대 경로를 먼저 지정해야 한다. 공개 예시는 `<PRIVATE_ROOT>/live-diagnostic-v1-001/`이고 실제 경로가 설정됐다는 뜻이 아니다. 그 아래 계획, run pending/result, 지속 호출 장부, 원본 HTTP wire, 어댑터 envelope/receipt를 구분한다. 실제 경로·프로젝트 ID·키·원문은 공개 기록에 넣지 않는다. 자격 증명은 서버에서 명시적으로 주입하며 이번 작업에서는 검색·출력·사용하지 않았다.

전송기 인스턴스 재생성으로 call_index가 다시 1이 되더라도 증거 파일이 충돌하지 않는 영속 할당이 필요하다. 어제 검사는 컨트롤러의 임시 번호 할당을 사용했으므로 실제 재시작을 넘는 준비 완료로 세지 않는다. 생성한 증거를 덮어쓰지 않고, 쓰기·권한 검사를 전송 전에 수행한다.

| 실행 전 확인 항목 | 현재 상태 | 충족 근거 또는 다음 확인 |
|---|---|---|
| 정확한 모델·스냅샷·텍스트 단가 | 문서에서 지정 | 실행 직전 재확인 필요 |
| 예정 계획·어댑터 설정 구조 | 오프라인 검사 통과 | 아래 재현 명령 |
| 전체 요청 입력 8,192 이하 강제 | **미구현** | 계수법·전송 전 거부·누적 문맥 경계 검사 |
| 지속 호출 예약 | 합성 검증 있음 | 동일 장부 사용, pending 우회 금지 |
| 실제 재시작 간 고유 wire 경로 | **미검증** | 영속 할당·저장 실패 검사 |
| 비공개 영속 증거 루트 | **미설정** | 절대 경로·배타 생성·권한 확인 |
| 서버 자격 증명·해당 모델 접근 | **확인하지 않음** | 존재하지 않는다고 단정하지 않음 |
| 외부 TLS·인증·설정 수용 | **미검증** | 준비 조건 충족 후 첫 실제 요청에서 검사 |

현재 상태는 BLOCKED다. 앞의 로컬 준비 항목을 충족한 뒤에만 이 명세의 실모델 진단을 시작한다. 실제 접근·설정 수용은 진단의 관찰 대상이며 이미 통과했다고 가정하지 않는다. 자동 실행기나 승인 UI를 새로 추가한 문서는 아니다.

## 진단의 통과·실패·불명 판정

- 정상 종료는 탈출 자체보다 **계획·요청·응답·usage·엔진 재생·결과 기록의 일치**로 판정한다. 형식 오류·불법 행동·length 종료·refusal·HTTP 오류·스냅샷 불일치를 숨기지 않는다. 원문은 해석·게임 반영 전에 보존한다.
- 연결이 정상이어도 팀은 예산 소진·잘못된 행동으로 끝날 수 있다. 이 결과를 배제하거나 원하는 7턴 경로로 강제하지 않는다. 실패 뒤 소개·예산·스냅샷을 바꾸어 같은 시행 ID로 다시 보내지 않는다.
- 응답 모델은 지정 스냅샷과 정확히 대조한다. ID와 usage가 없거나 처리 여부가 불명확하면 그 범위를 결측·미해결로 남긴다. 엔진 통과와 공급자 호출 진위 인증은 다른 주장이다.
- 실제 에피소드 1개가 정상이어도 자유 소개의 행동 효과·조건 차이·재미·학습은 주장하지 않는다. 관계 문구 조작·동일 설정 반복과 사용자 관찰은 별도 계획이다.

## 오늘 수행한 오프라인 구성 검사 재현

저장소 루트에서 아래를 실행한다. 외부 네트워크·모델 요청은 발생하지 않는다. 선언된 model 계획을 동결·읽기 대조하고 어댑터를 **생성만** 하며 호출하지 않는다. 따라서 model receipt나 실제 응답을 만들어 내지 않는다.

```python
import json, re, sys
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0, str(Path('llm-persona-game/scripts').resolve()))
from bind_escape_v3 import freeze, read, digest
from openai_chat_adapter_v3 import ChatAdapter
from observe_escape_v3 import messages
from replay_escape_v3 import GateState
p = Path('llm-persona-game/protocols/02-minimal-live-diagnostic.md')
m = json.loads(re.search(r'```json\n(.*?)\n```', p.read_text(), re.S).group(1))
plan, limits = m['plan'], m['limits']
assert len(plan['runs']) == 1 and plan['evidence'] == 'model'
assert plan['provider_config']['model_snapshot'] == 'gpt-5.4-mini-2026-03-17'
assert plan['provider_config']['generation'] == {'max_completion_tokens': 256}
assert limits['reserved_calls'] == sum(r['max_attempts'] for r in plan['runs']) == 11
assert limits['output_tokens_per_request'] == 256
assert limits['input_tokens_per_request'] == 8192
cost = Decimal(11) * (Decimal(8192)*Decimal('0.75') + Decimal(256)*Decimal('4.50'))/Decimal(1000000)
assert cost == Decimal('0.080256') < Decimal(limits['proposed_token_charge_ceiling_usd'])
calls = []
def forbidden_transport(body):
    calls.append(body)
    raise AssertionError('Offline check must never transmit')
with TemporaryDirectory() as directory:
    root = Path(directory)
    freeze(root/'run', plan)
    assert read(root/'run'/'plan.json')['plan'] == plan
    ChatAdapter(plan, plan['runs'][0]['run_id'], root/'receipts', forbidden_transport)
    assert not list((root/'receipts').iterdir())
    obs = messages(GateState(), plan['runs'][0]['profiles']['holder'])
    assert json.loads(obs[1]['content'])['persona_text'] == plan['runs'][0]['profiles']['holder']
assert not calls
assert all(v not in ('passed', 'ready') for v in m['gates'].values())
print(json.dumps({'plan_sha256':digest(plan), 'conditional_token_cost_usd':str(cost),
                  'readiness':'BLOCKED', 'transport_calls':len(calls)}))
```

이 검사는 설정 문서의 일치만 확인한다. 실제 토큰 상한 강제나 API 호환성을 확인한 것은 아니다.
