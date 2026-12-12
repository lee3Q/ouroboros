# P2 · 짧은 승인 조건과 폐기 이력

[단계별 전수표와 입력 링크](evidence/matrix.md) · [사전 기준](protocol.md) · [신규 사례](cases.json) · [독립 수리 결과](blind.json)

**판정은 조건부 실패다.** #3143의 추가 병합에 정제 목록을 넘겨도 기존 의무가 사라지지 않는다.
#19에서 원장 인용을 추가해도 이미 Constraints에 들어간 문장은 남는다.
별도 승인표로 목록을 교체한 경로와 #19 원장 단독 경로는 이번 파일 기준을 충족했다.
실제 승인은 없다. 가상 선택 6건만 실행했다. 승인 없는 unsigned와 어느 장식을 빼야 할지 모르는 unclear는 외부에서 보류했다.
목표와 공통 제한 및 전체 응답을 합쳐 최대 205자다. 긴 입력, 상태 전이 직렬화, 의미 자동 판정은 다루지 않는다.

## 표 읽기

- OK는 현재 조건 보존, M은 누락, R은 폐기문이 의무로 잔존, H는 이력으로만 표시된 인용, U는 회차 권한 표시가 없는 인용이다. RH는 별도 이력 표시와 동시에 제약에도 남았다. 대시는 미실행이다.
- 3135는 목록 경로의 별도 통합 검토 입력이다. 같은 입력을 사용하는 행에 반복 표시한다. Seed 이후 각 칸은 전체 입력에서 확인한 제약과 응답이다. File은 실제 임시 파일을 읽은 결과다. Record는 제품의 completion 기록이다.
- raw는 #3143 생성 후보 그대로의 부정 대조다. D5는 원문과 폐기 회차를 archive.json에 격리하고 사전 승인 목록만 대입한다. ledger는 해당 버전의 원장 단독이다. +quotes는 #19에서 목록과 원장 인용을 함께 넣어 본 추가 진단이다. 서로 다른 브랜치를 병합하지 않았다.
- #5 restore는 원장에 승인→철회→재승인이 있으나 Seed에서 마지막 동일 응답이 사라지고 모든 단계에 두 인용만 남는다. 문자 대역은 첫 값을 골라 우연히 통과했다. 독립 수리자는 rim을 제거해 실패했다. #19에서는 세 회차와 최종 Current가 남는다.
- withdraw에서 기존 seal=crane이 raw의 의무로 남는다. D5에는 사라지고 #19 ledger에서는 History로만 남는다. 공통 sync=offline은 유지됐다. 철회 자체를 금지로 바꾸지 않았다. 선택 필드를 생략하라는 별도 목표로 파일을 채점했다.
- 동일한 여섯 사례의 48개 경로 중 46개가 수리까지 도달했고 둘은 clean으로 종료했다. 234개 단계 입력을 기록했다. 파일 실패는 raw 두 버전 각 4건, raw+quotes 4건, #5 ledger 4건이다. 모두 repaired로 기록됐다. 이 기록은 작업자가 응답했다는 뜻이며 수리 이후 재판정은 없다. 서로 독립인 48개 표본이나 개선율로 해석할 수 없다.

## 경계와 근거

- D5 c48a2a33a800411cba846ca7dff5e863af271023 experiments/d5/check.py의 generate, project, render를 읽고 원본 해시를 확인한다. 고정 예제와 길이 시험은 실행하지 않는다. 새 입력에 동일한 전체 문서 검사와 외부 목록 교체 방식을 적용한다.
- #3143 d388b3cb006d3d14cb68dc3f94624c83d4440607에서 실제 session Seed와 GenerateSeedHandler.handle을 호출한다. 인터뷰 저장소, 생성 모델과 승인 게이트 입력은 대역이다. #3135 25701b9b87c4fd6861183200e7234258d6cb7525에서 Seed YAML 왕복, build_integration_contract와 coordinator._build_review_prompt를 실행한다. 통합 검토 모델 판정은 없다.
- #5 356915ee36742628f016fb803d0bfe1c6ef3f779 및 #19 43ce67772ae02ba38528c337de44aafb3aa8f236의 auto.requester.requester_answer, AutoAnswerer.apply, 원장 왕복, synthesize_seed_from_ledger와 with_ledger_carryover를 사용한다. 5.json과 19.json은 해당 원장 항목이다. 공통 제한은 별도 키다.
- 원본 D5만으로는 expected_experience가 없어 complete_after_run이 건너뛴다. plain에서 두 버전 모두 확인한다. 전과정 비교를 위해 하네스가 목록을 sourced_scope에 반영하고 모든 경로에 동일한 가상 기대 경험을 제공한다. 원장 경로는 자체 scope를 사용한다. 자동 연동을 입증하지 않는다.
- 각 경로 JSON은 왕복한 Seed, orchestrator.runner의 build_system_prompt 및 build_task_prompt, completion_pass.complete_after_run의 실제 호출 입력과 도구, 응답, 파일 전후, 최종 기록을 담는다. 전체 런타임 실행과 완료 이벤트는 대역이다. runner 대역은 system에서 설정을 읽으며 task는 별도 기록한다. 브라우저와 외부 모델은 사용하지 않는다.
- 파일 대역은 Constraints와 Current 및 미표시 응답에서 최초 key=value를 택한다. 언어 이해를 하지 않는다. 최초 title 누락, fix의 frame 회귀를 의도적으로 만든다. 검토 대역은 해당 두 필드만 읽어 결함을 반환한다. 별도 최종 검사가 전 필드를 비교한다. U만으로 의무 재유입을 선언하지 않는다.
- 서로 대화 이력을 공유하지 않는 독립 작업자 4명에게 각각 수리 입력과 직전 파일만 제공했다. 해시로 입력을 대조하고 반환된 JSON을 임시 파일에 써서 다시 읽었다. 19-raw 철회와 5-ledger 재도입은 실패, 19-ledger 철회와 19-D5 명확한 부분철회는 통과했다. 재실행은 저장된 결과를 사용한다. 제품 모델 정확도나 일반화 근거가 아니다.

## 1분 검수

저장된 표에서 withdraw와 restore를 열고 rules, history, unmarked, after와 record를 비교한다.
Python 3.12와 PyYAML이 있으면 아래 첫 명령은 기존 근거를 다시 채점한다. 전체 재현은 저장소 루트에서 실행한다.
origin은 실험 포크, upstream은 원본 읽기용 원격이다. 두 fetch는 객체가 없는 경우에만 필요하다.
기준 main은 0a73acfb96435c7736d51ccd1001787252fc242d다.

```bash
(cd experiments/p2-0410 && python score.py evidence)
git fetch --no-tags origin refs/heads/cloud-rd/d/preflight-d5 refs/pull/5/head refs/pull/19/head
git fetch --no-tags upstream refs/pull/3135/head refs/pull/3143/head
uv sync --python 3.12 --frozen --no-dev --no-install-project
PATH="$PWD/.venv/bin:$PATH" bash experiments/p2-0410/run.sh
```

run.sh는 임시 디렉터리에 각 고정 SHA의 src를 독립적으로 풀고 결과 전체를 diff한다.
종료 코드 0은 예상된 실패까지 재현했다는 뜻이다. 제품 변경이나 자동 철회 정책은 포함하지 않는다.
