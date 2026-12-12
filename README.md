# I4 고정 후보 검수 · HOLD

## 1분 검수

[results.tsv](results.tsv)에서 found와 miss의 마지막 파일 SHA-256을 비교한다. 두 번째 줄의 마침표가 빠진 동일 파일이다. 최종 검토가 결함을 보고하면 평가가 막히고, 놓치면 평가로 넘어가 Stage 1이 승인한다. 양쪽 모두 CLI 종료값은 0이다. [ci.tsv](ci.tsv)의 0건은 미확인이다. 사용자 첫 검수 순서는 기존 Air 원본 #3158을 유지한다.

## 고정 범위

[핀](pins)과 [원격 이름](refs), [head·tree·직접 부모](graph), [56개 고유 커밋과 부모](ancestry), [단계별 기준점과 결과 tree](trees), [제품 경로](product-paths)를 대조한다. Q00과 포크 main은 동일했다. Git 2.56.1 merge-tree가 핀 순서대로 만든 최종 tree는 `ea14db11e297e8eb181ef5a6fc01e94be7a58c64`, src tree는 `44b7918762e73244a548473138ce224a6cb373a4`다. 127개 경로 중 src 40개, +2554/−352줄이다. S2의 기준점은 Q00 직전 179cf493이다. Q00 변경을 유지했다. C7·U1 공통 #19와 선행 #5는 한 번만 포함됐다. F3·R5c의 authoring_handlers.py 변경은 각각 Seed 생성과 인터뷰 시작에 적용됐다. 수동 해결은 없었다. 임시 부모 객체는 로컬에만 존재한다. I2·I3은 비교 자료이고 P5는 제외했다.

## 사전 기대와 관측

[oracle](oracle)은 첫 제품 실행 전에 로컬에 기록했다. SHA-256은 `2f772145dbab7306a9669446d8ab80d44c373272481234c3260e61d5e40cafd5`다. 외부 시각 인증은 없다. 기존 사례와 별도로 같은 파일의 정밀도 판정, 선택에서 승인까지, 실제 runner 호출, 비용 이벤트 투영과 스트림 실패를 연결했다.

| 입력 | 이전 또는 음성 대조 | 후보와 정상 대조 |
|---|---|---|
| 선택지 Email 2→3 | R5b 기본 경로는 기존 2로 City 저장 | R5c 기본 stdio에서 오래된 선택 거부, 파일과 호출 수 불변. 다시 표시한 3, 복수 3·1, 정상 2에서 Email 보존 |
| 선택 이력과 NEL | 낡은 manifest snapshot 거부. M4 YAML은 NEL→공백, 1 실패 8 통과 | 세 선택 모두 승인 digest, YAML, U1 파일 재로드 일치. 후보 YAML 9 통과 |
| 승인 철회·재도입 | pending, 개수 오류, 잘못된 snapshot 거부 | 재승인만 Notice 복구. 이력에 없는 footer도 신뢰한 호출자가 승인했다고 기록하면 수용 |
| 통합 검토 한도 | 4001·32001은 검토 호출 0, 이후 작업은 하네스가 생략 | 3999·4000·31999·32000 전달 및 출력 일치 |
| 같은 NEL 파일, 임계값 1 | C8에서 99.999999999999999% 승인, 100.0% 승인 | C9 두 단위 대조 통과. 교차 입력 99.9999999999999999% 거절, 100.000% 승인. 두 표시 점수 모두 1.0 |
| 질문·응답·재개 후 오류 | Q00으로 같은 JSON을 다시 저장하면 응답은 남고 ledger 소실 | SDK 합성 보고 0.125 + 오류 전 0.375 = 0.5 및 확장 필드 유지. 실제 지출과 무관 |
| 동일 시각 SQLite 두 행 | 2.5 HUD 커서 거부, 3.0에서 변화 없음 | N4 한 행씩 중복·누락 없이 읽고 consensus ID 대조. T3 stdio에서 2와 2.0 동일, 오류 행 표시 |
| R7 로컬 자식 | 비정상 23, 타임아웃 부분 출력, 조기 종료 29 진단 유지 | 일반·대용량 양방향 성공. 5개 결과를 InterviewUsageEvent에 전달해 미보고 비용·토큰은 unknown |
| S2 재시작 | old_plan 등 11개 불일치 유형 거부 | worker와 adapter의 중간·종료·재검증·호환 필드 등 대조. 진행 0의 모든 구형 형식을 거부하는 정책은 아님 |

## 실제 경로와 대역

- I3의 check.py 및 fixture.json을 고정 객체에서 읽고 F3 stdio.patch와 [추가 차이](cross.patch)를 적용한다. 실제 MCP SDK 파이프, 승인 처리, YAML, 파일, SQLite JobManager, StartExecuteSeedHandler, 완료 검토·수리·재검토 순서 RWRWR, coverage 실행, EvaluationPipeline Stage 1, job result stdio와 CLI 본문 일치를 검증했다. 9개 완료와 2개 차단이다.
- F1 예산 검사는 합성 슬라이스와 실제 소유권 검사·coordinator를 쓴다. restore와 nel은 실행 핸들러 안에서 실제 OrchestratorRunner.execute_seed와 SQLite도 실행했다. 런타임 응답은 합성이다. 외부 실행 핸들러 성공값, 파일을 만드는 작업자, 검토 응답, 평가 큐는 대역이다. 큐가 실제 Stage 1을 호출한다. 정밀도 두 입력은 같은 산출물에 별도 명령으로 수치를 공급한다. 의미 평가와 실제 작업자의 품질은 확인하지 않았다.
- [선택 검사](choice.patch)는 기본 팩토리와 실제 stdio, SDK 대역을 쓴다. 첫 응답 뒤 하네스가 두 번째 답·완료 상태·모호도·승인 명세를 명시적으로 채운다. 낡은 snapshot은 MCPError로 전달돼 처음의 도구 오류 반환값 전용 검사를 고쳤다. [원장](ledger.py)은 설치한 SDK 타입에 query만 대체한다. 하네스가 재개한 원장으로 진행 이벤트를 만든다. N4 시간·ID와 T3 rowid는 별개이며 자동 연동 주장은 없다. [스트림](r7.patch)은 실제 하위 프로세스와 파이프를 사용한다. Codex 결과를 공통 이벤트로 변환하고, Claude E1 보고 비용은 별도 SDK 경로에서 대조했다.
- 신규 제품 반례는 확정하지 못했다. 검토 누락, 호출자 신뢰, 구버전 재저장은 기존 한계다. 신규 제품 후속은 만들지 않았다.

## 회귀와 차단

Debian 13 Linux x86-64, uv.lock 고정 dev + 별도 extra. 프로젝트는 OS Independent, Python ≥3.12, 분류자 3.12·3.13·3.14다. 타 OS와 3.14는 미실행이다. [변경 단위 36파일](units)과 checkpoint 통합 파일을 각각 실행했다. 전체 단위 993파일은 실행하지 않았다. 범위 밖 외부 실행·네트워크 의존 검사의 격리는 검증하지 않았다.

| 환경 | 원 실행 통과 / 실패 / 건너뜀 | 실패 구성 |
|---|---|---|
| 3.12.14 mcp 2.3.0 | 3489 / 327 / 26 | Git 경계 316, HTTP 11 |
| 3.13.5 claude-agent-sdk 0.2.176, mcp 1.28.1 | 3498 / 350 / 14 | 같은 327과 MCP 2 전용 23 (모듈 22, TextContent 1) |

임시 경로 상위의 빈 Git 표식으로 신원 조회가 실패했다. [진단 대조](control.py)는 해당 표식의 lstat만 없다고 가정하고 로컬 HTTP 서버를 대체했다. 두 환경 각각 605 통과, 12 건너뜀, HTTP 자체 검사 1 제외다. 원 실행 실패를 지우지 않는다. MCP 추가 6파일은 109 통과다. 전체 성공으로 해석할 수 없다.

[차단기](guard.py)는 빈 임시 HOME, 제한 PATH와 종료 126 스텁, 환경 허용 목록, 하위 프로세스까지 socket·connect·io_uring_setup 거부를 사용한다. SDK 번들 실행 파일은 설치 폴더 밖으로 옮겼다. 두 CLI와 자식 IPv4·IPv6·Unix 소켓 거부를 선검증했다. 두 원 실행에서 사전 검사 외 스텁 1회씩 기록됐다. 추적 재실행은 두 환경 모두 도구 등록 codex 버전 조회였다. 최종 차단기는 이 버전 조회 외 스텁 시도를 오류 처리한다. 교차 검사 스텁 적중 0, 실제 모델 CLI·유료 호출 0. 절대 경로 실행 전체를 통제하는 보안 경계로 보증하지 않는다.

GitHub GET의 Draft #5·19·20 head는 지정값과 일치했다. 2026-12-12 20:35:49–55 UTC check-runs에서 #5와 #20 실패는 Issue link present 각각 2건·1건이다. #19와 신규 11개 head는 각 0건이다. 정적 공개 검수는 11개 head별 merge-base 이후 비제품 경로 90회·고유 87개에서 추가된 fixture·표·검증 코드와 이 자료에 한정했다. 합성 placeholder 외 실제 비밀·개인 원문·환경 식별자·내부 지시 유출을 발견하지 못했다. 전 이력·런타임 로그 보증은 없다.

## 재현

이 자료의 루트에서 Git 2.56.1, Bash, patch, tar, uv, 두 Python, libseccomp.so.2가 있는 일회성 Linux 환경을 쓴다. 아래에서 REPO는 핀을 이미 보유한 로컬 제품 저장소 경로다. 누락 객체는 제품 저장소 대신 새 scratch에서 읽기 fetch한다. replay는 새 빈 저장소에만 실행한다. 상세 로그는 비공개로 유지한다.

```bash
h=$PWD
s=$(mktemp -d)
git init -q "$s"
git -C "$REPO" rev-parse --path-format=absolute --git-path objects > "$s/.git/objects/info/alternates"
cd "$s"
git fetch --no-tags --no-write-fetch-head https://github.com/lee3Q/ouroboros.git $(cut -d' ' -f2 "$h/pins")
bash "$h/replay.sh"
```

[실행 명령](replay.sh)은 의존성을 먼저 받는다. 이후 검사는 순차 실행하며 원 회귀의 실패 코드를 따로 표시한다. [비교](before.sh)는 이전 핀의 알려진 실패를 기대한다. [검증](verify.py)은 비공개 cross 로그에서 허용 열만 추출해 results.tsv와 비교한다.
