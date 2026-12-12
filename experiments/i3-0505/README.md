# I3 승인 Seed에서 최종 파일과 자동평가까지

**출시 판정 보류.** #5 연결로 승인 조건을 잃던 7건이 모두 복구됐다. F1은 초과 계약의 검토를 명시적으로 거절했다. 하지만 원문 NEL이 F2 응답에서 변형된다. 최종 검토가 놓친 오류도 자동평가로 넘어간다.

## 1분 검수

이 디렉터리에서 `python3 verify.py`로 저장된 판정과 알려진 실패를 확인한다. [원본 입력](fixture.json)과 [영수증](receipts.jsonl)의 found, miss를 비교한다. 잘못된 파일의 SHA-256과 세 번의 출력이 같다. 마지막 응답만 다르다. 성공한 실행은 두 경우 모두 MCP success=true, isError=false, CLI 종료 0이다.

| 조건 | 실제 파일 | 마지막 검토 | 자동평가 |
|---|---|---|---|
| found | 둘째 줄 마침표 누락 | found, fix_failed | executed_unverified, 큐 0회 |
| miss | 같은 파일 | clean, fixed | evaluation_enqueued, Stage 1 승인 |
| withdraw / restore | Notice 철회 / 재도입 일치 | clean | 각각 Stage 1 승인 |
| nel | 승인 당시 U+0085가 공백으로 변함 | clean | Stage 1 승인 |
| 단일 3999·4000 / 총 31999·32000 | 원문 전달, 출력 일치 | clean | 모두 Stage 1 승인 |
| 단일 4001 / 총 32001 | 통합 검토 호출 0회 | Integration unverified | 하네스가 후속 실행 생략 |

## 비교와 원인

- [단독과 #5](pair.jsonl)는 F2의 7가지 승인과 보류 2가지를 같은 프로세스 안에서 각각 생성하고 소비한다. current는 #3143 기반 F2다. runner에는 조건이 있지만 이후 네 호출에서 빠져 실제 badge.json에 sync=offline조차 남지 않았다. #5를 추가하면 다섯 호출 모두 조건이 보존되고 0/7에서 7/7로 바뀐다. 두 버전 모두 이 구간에는 repair 후 검토가 없다. 원본 P2는 48경로·234단계·파일 실패 16건과 보관 증거 전체를 대조한다.
- [P1 대조](caps.txt)의 열은 항목 길이, 줄 상한, 검토 호출 수, 통합 성공이다. 원본 #3135에서는 상한 2와 3이 4001자에서 같은 프롬프트가 되어 세 줄 모두 허용됐다. 새 검사는 P1의 후보를 두 모드로 실행하고 같은 판정 함수와 조건을 F2/F1에 연결한다. 4000자에서는 2를 거절하고 3을 허용한다. 4001자에서는 둘 다 검토 전에 거절한다. 총량은 제목·글머리·개행을 포함한 Python 문자 수다. 합성 AC 두 개가 성공한 다중 슬라이스 경로에 한정한다.
- [새 사례](check.py)는 승인 전 기록, 철회 행, 같은 슬롯의 재승인을 구분한다. 오래된 snapshot, pending, 잘못된 개수는 보류됐다. 반면 이력에 없는 footer를 호출자가 승인했다고 적고 개수를 맞추면 수용됐다. digest는 서명이나 승인자 인증 수단이 아니다. 외부 결정의 완전성과 진실성은 호출자에게 맡긴다.
- `Keep A\u0085B verbatim.`은 승인 객체와 U1 save_seed/load_seed 직접 왕복에서 보존된다. F2 authoring_handlers의 allow_unicode=True YAML을 safe_load하면 `A B`가 된다. U1은 이미 바뀐 문자열을 그대로 보존한다. F1, runner, completion, 평가 입력까지 변형된 값이 이어진다. 작업자가 출력한 마지막 줄도 `A B`다. F2가 내보낸 응답과 U1 저장 경계를 분리해 검사했다.

## 실제 경로와 대역

디스크 InterviewState → GenerateSeedHandler → YAML → U1 → F1 통합 검토 후 같은 Seed를 StartExecuteSeedHandler에 준다. 이 연결과 초과 시 중단은 하네스가 수행한다. 자동 인터뷰나 분산 실행 전체를 검증한 결과로 확대할 수 없다. 통합 검토는 실제 ownership, coordinator와 대역 AC 결과·판정 transport를 쓴다. runner 프롬프트는 제품 함수로 조립한다. 성공 실행 핸들러, 파일 작성·수리 정책, 검토 답변, 평가 큐는 대역이다. 브라우저와 대시보드는 끈다.

실제 complete_after_run이 읽기·쓰기·읽기·수리·최종 읽기(RWRWR)를 지시한다. 매 검토에서 tasks.py를 별도 Python 프로세스로 실행하고 마지막에 다시 확인한다. 새 규칙은 기존 fixture를 보지 않은 설계자가 만들었다. 두 독립 검토자에게 각각 조건과 한 출력만 주고 얻은 답변을 fixture에 고정했다. found와 withdraw에서 이를 재생한다. miss는 의도적으로 NONE을 넣은 대조군이다. 모델 정확도나 자연 발생률을 측정하지 않았다.

제품의 자동평가 gate가 큐 호출을 결정한다. 호출 시 Seed와 AC를 확인하고 coverage.py로 실제 파일을 실행한다. 실제 EvaluationPipeline은 coverage report만으로 Stage 1을 수행한다. 한 줄짜리 프로그램은 잘못된 출력도 100%다. Stage 2·3과 별도 평가 워커는 실행하지 않는다. JobManager와 파일 SQLite를 닫은 뒤 별도 MCP 서버의 JobResultHandler를 SDK stdio로 호출하고 새 CLI 프로세스의 job result 본문과 대조한다. stdio 검증 범위는 조회다.

## 재현

포크의 이 브랜치 루트에서 Linux, Git, Bash, Python 3.12, libseccomp.so.2, uv를 사용한다. [pins](pins)는 main, F1, F2, #5, #19, U1, C7, C8, P1, P2, D5, #3135, #3143 순이다. 전체 이력이 있는 복제에서 다음을 실행한다.

```bash
set -eu
h=experiments/i3-0505
git fetch --no-tags origin $(head -11 "$h/pins")
git fetch --no-tags https://github.com/Q00/ouroboros.git $(tail -2 "$h/pins")
tmp=$(mktemp -d)
UV_PROJECT_ENVIRONMENT="$tmp/env" uv sync --python 3.12 --frozen --no-install-project --extra mcp
bash "$h/replay.sh" "$tmp/env/bin/python"
```

[prepare.sh](prepare.sh)는 임시 디렉터리에만 원본을 푼다. #5 → #19에서 U1과 C7이 갈라진다. F2 위에 C7의 main 대비 변경, U1의 #19 대비 변경, C8의 main 대비 변경, F1의 공통 조상 179cf493c0151d15b1b9a6b80e5fb076836ccc49 대비 변경을 src에만 적용한다. 각 파일은 원본 blob과 대조한다. 추가 테스트는 해당 고정 객체에서 꺼낸다. 제품 통합 커밋은 만들지 않는다.

테스트 자식은 비운 환경과 임시 HOME, 제공자 CLI 차단 PATH를 사용한다. [guard.py](guard.py)는 seccomp로 socket, connect, io_uring_setup을 거부하고 소켓 차단을 확인한다. asyncio의 socketpair와 stdio 파이프는 유지한다. 차단 명령 호출 흔적이 있으면 실패한다. 절대 경로 실행 전수 감사는 아니다. 재생 시 외부 모델은 사용하지 않는다. 최초 출력 경로에 상세 로그가 남는다. 기준 실행에서 단위 163건 통과, 선택적 네이티브 Go 2건은 컴파일러 부재로 생략했다. 전체 재생 성공은 알려진 실패까지 일치한다는 뜻이다.
