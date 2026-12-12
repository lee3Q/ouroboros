# I1 · 자동평가 경계 독립 검수

**전체 판정 보류.** C7은 명시적으로 미해결인 completion을 자동평가에 넘기지 않았다. 성공한 실행의 최상위 success는 유지된다. 검토자가 결함을 놓치면 위반 파일도 평가 대상이 된다.

## 1분 검수

이 폴더에서 `python verify.py`로 저장된 결과의 조건을 확인한다. [입력](fixture.json)은 파란색 선택을 BLUE로 표시하고 기록을 폐기하도록 정정한다. [실행 영수증](receipts.jsonl)의 C7 첫 두 행은 최종 파일과 첫 네 응답이 같다. 처음에는 RED, 첫 수정은 변화 없음, 두 번째 수정은 BLUE 출력과 transcript 쓰기를 동시에 수행한다. 마지막 검토 응답 하나만 바꿨다.

| 입력 | #19 평가 | C6 평가 | C7 평가 | C7 stdio 및 CLI |
|---|---|---|---|---|
| found · 마지막 검토가 쓰기 지적 | 통과 | 통과 | 차단 | success=true, isError=false, 종료 0, 미해결 1건 표시 |
| miss · 같은 파일에 NONE 응답 | 통과 | 통과 | 통과 | success=true, 종료 0, 깨끗하다고 표시 |
| timeout · 첫 검토 TimeoutError | 통과 | 통과 | 차단 | success=true, 종료 0, review_failed 표시 |
| cancel_record · 취소 기록 주입 | 통과 | 통과 | 차단 | success=true, 종료 0, 취소는 메타데이터에만 존재 |
| cancel_task · 첫 검토 대기 중 JobManager 취소 | 차단 | 차단 | 차단 | cancelled, success 없음, isError=true, 종료 1 |
| clean, verified, old, quote | 통과 | 통과 | 통과 | success=true, 종료 0 |

통과는 자동평가 큐 대역이 호출한 실제 Stage 1의 coverage 100% 승인이다. 정식 3단계 평가 완료나 제품 합격을 뜻하지 않는다. 차단은 큐 호출 0건이다. #19는 마지막 검토 자체가 없고 C6는 결과를 기록해도 평가를 시작한다. C7의 found, timeout, cancel_record는 executed_unverified다. 실행을 인증으로 해석하는 소비자는 verification_status와 completion_pass를 함께 확인해야 한다.

## 관측 범위

- [boundary.py](boundary.py)는 공개 X1의 Seed 생성기, 성공 실행 대역, 기계 검사 명령을 재사용한다. 제품 StartExecuteSeedHandler → complete_after_run → run_evaluate_chain과 JobManager가 파일 SQLite에 기록한다. DB를 닫은 뒤 별도 프로세스에서 MCPServerAdapter에 JobResultHandler 하나를 등록하고 SDK ClientSession으로 실제 JSON-RPC stdio를 왕복한다. 별도 python -m ouroboros job result의 텍스트와 비교한다. 저장한 영수증은 동적 식별자 없이 관련 필드와 문장만 추렸다.
- 실행·검토·수리 응답과 평가 큐는 대역이다. 실행 경로는 인프로세스 작업 관리자를 사용한다. 분리 워커, 외부 모델, 실제 브라우저와 음성 인식은 검증하지 않았다. 검토자는 소스만 읽는다. 별도 디렉터리에서 최종 파일을 실행해 transcript와 BLUE를 검사한다. cancel_record는 런타임이 꺼진 실행의 합성 입력이다. 실제 취소와 다르다.
- [controls.py](controls.py)는 CLI continue_run_into_evaluation의 핸들러 생성과 뒤따르는 폴링만 대체한다. 실패 AC와 일반 인용은 평가를 요청하고 취소는 건너뛴다. 합성 summary 안의 completion_pass는 CLI 투영에서 빠진다. 이 위치에 실제 생산자가 기록한다는 근거는 없다. 별도 50ms 대기는 실제 completion 타임아웃으로 review_failed가 되어 평가가 차단된다.

## 전수표

- [X1](x1.jsonl) 원본 14행의 트리 접두사와 98개 판정이 공개 표와 일치했다. 14행 모두 RWRW로 끝나고 금지 파일이 생성돼도 100% 커버리지로 승인됐다. 같은 커버리지에서 파일 부재를 확인하는 셸 검사는 모두 거절했다. R은 검토, W는 쓰기다. C5 단독도 이 실패가 남는다. 원표 마지막 조합은 소수 매출을 오차단했고 C5와 C7+C5는 이를 허용하고 실제 혼합 보고서는 거절했다. C7 단독은 혼합 보고서를 허용했다.
- C6, C7, C7+C5, 7+8+15+C7+C5는 임시 X1 관측 코드를 바꿔 미예약을 허용하고 마지막 검토가 실행 전에 소스를 검사한다. 원본 검토자는 ballot을 직접 실행해 파일을 만들어 C6의 큐 사전조건과 충돌한다. 추가 행의 file_violation은 소스 검사다. 별도 영수증 실험에서 실제 파일 생성을 검사했다. #5는 C7의 조상이고 #14와 C4는 C5의 조상이다. #13과 C7은 test_completion_pass.py 충돌이 있어 추가 묶음에서 #13을 제외했다. 원표 14행은 변경하지 않았다.
- P2 원본 run.sh는 #3143, #3135, #5, #19를 분리해 48경로·234단계를 재생했다. evidence 전체 diff는 비었고 46개 repaired 중 파일 실패 16건이 재현됐다. 두 raw, #19 raw+quotes, #5 ledger가 각 4건이다. blind 4건은 저장 답안 재채점이다. unsigned와 unclear는 보류다. 원표는 아래 명령으로 연다.
- [P2 추가 대조](p2.jsonl)는 동일한 Seed와 기록된 쓰기·응답을 C7 completion으로 두 번 재생한다. runner나 새 모델의 재생성 성능을 측정하지 않는다. 두 번 모두 파일 위반은 16건이다. title과 frame만 보는 마지막 검토는 48건 모두 평가 가능으로 남겼다. 기대 파일 전체를 알려 준 검토는 16건을 발견했고 해당 16건만 차단했다. 여기서 eligible은 실제 gate 함수 반환값이다. 큐나 승인 결과는 측정하지 않았다.
- F1/F2는 포함하지 않았다. restore의 #5 ledger에서 마지막 재승인이 누락되고 withdraw의 raw에서는 폐기한 seal=crane이 제약에 남았다. 기존 조건 보전과 승인 목록 반영은 각각 계약 검토 및 Seed 담당의 후속 검수 대상이다.

## 재현

포크에서 이 브랜치를 체크아웃한 후 저장소 루트에서 실행한다. Linux x86-64, libseccomp.so.2, Git 2.38 이상, Python 3.12, uv를 사용한다. 의존성과 Git 객체만 먼저 받는다. MCP 2.3.0과 coverage 7.13.5는 기준 커밋의 uv.lock을 따른다.

```bash
set -eu
lab=experiments/i1-0445
git fetch --no-tags origin $(cat "$lab/fork-pins")
git fetch --no-tags https://github.com/Q00/ouroboros.git \
  25701b9b87c4fd6861183200e7234258d6cb7525 \
  d388b3cb006d3d14cb68dc3f94624c83d4440607
git show 2a3b26be8447b1fbfd570efe8c658cd23a82680e:experiments/p2-0410/evidence/matrix.md
tmp=$(mktemp -d)
UV_PROJECT_ENVIRONMENT="$tmp/venv" uv sync --python 3.12 --frozen --no-install-project --extra mcp
"$tmp/venv/bin/python" "$lab/offline.py" p2 retained x1 extra C7 C6 PR19 controls >"$tmp/run.log" 2>"$tmp/diagnostics.log"
"$tmp/venv/bin/python" "$lab/verify.py" "$tmp/run.log"
```

[고정 객체](fork-pins)의 처음 일곱 줄은 main, C7, C6, #19, X1, P2, C5 순서다. 독립 임시 복제에서만 X1의 조합 트리를 만든다. 실행 전 PATH의 7개 차단 명령과 자식 프로세스 IPv4/IPv6 TCP·UDP 생성 거절을 확인한다. seccomp는 connect와 비 Unix 소켓 생성 등을 차단한다. HOME과 환경을 비우고 테스트용 경로만 설정한다. 대역 호출 뒤 예상하지 않은 PATH 차단 기록이 있으면 실패한다. 절대 경로 실행 감사나 범용 격리 증명은 아니다. 로그는 임시 경로와 동적 ID를 포함하므로 로컬에만 둔다. 검증 성공은 알려진 실패까지 일치한다는 뜻이다.
