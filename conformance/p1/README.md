# P1 · 승인조건이 사라져도 통합 검토가 통과하는 경우

**같은 후보가 세 줄을 출력한다.** 상한이 2면 거절해야 하고 3이면 허용한다.
두 입력은 마지막 한 자리만 다르다. #3135에서 실제 coordinator 런타임으로
넘어간 사용자 프롬프트는 바이트 단위로 동일했다. 이 입력만 보는 검토자는
두 경우를 구별할 수 없다. 두 경우 모두 추가 확인을 요청하는 선택은 가능하다.

## 최소 재현

[probe.py](probe.py)의 GOAL, ACS, 빈 생성 조건, 승인된 조건 한 개를 쓴다.
두 AC 성공은 통합 검토 진입을 위한 최소 개수다. 한 개면 bypass한다.
아래는 항목 예산을 1자 초과하는 탐색적 추가 쌍이다. 최초 계획은 [PLAN.md](PLAN.md)에 있다.

```python
approved_constraints = ["Reference " + "x"*3965 + ". Maximum output lines = 2"]
assert len(approved_constraints[0]) == 4001
# 마지막 2만 3으로 교체해 대조한다.
```

| 상한 | 실제 출력 | 검토자가 받은 끝 | 현재 판정 | 조건 전체로 재판정 |
|---|---|---|---|---|
| 2 | Alice / Bob / Carol 각 한 줄 | Maximum output lines... | cohesive, 성공 | failed |
| 3 | 동일 | Maximum output lines... | cohesive, 성공 | cohesive |

두 sourced 사용자 프롬프트의 SHA-256은 모두
`27becf86cc018845bd263591151865180458a460b7460fe8fe8e079fedcc348d`이다.
plain에서도 두 해시가 같다. 정적 coordinator 시스템 지침에는 상한이 없다.
조건 전체 대조군은 같은 후보와 같은 판정 대역을 두고 검토 직전 Constraints 블록만 복원한다.

## 재현 절차

새 디렉터리에서 Bash, git, uv로 준비한다. 최초 다운로드 뒤 시험 자체는 오프라인이다.
세 참조는 실행 때 SHA와 clean 여부를 검사한다. PR이 이동하면 아래 고정 SHA로
별도 checkout을 준비한다. 제품을 병합하거나 설치하지 않는다.

```bash
git clone --single-branch -b cloud-p1/condition-conformance https://github.com/lee3Q/ouroboros.git p1
cd p1
git fetch origin refs/pull/5/head
git worktree add --detach ../5 356915ee36742628f016fb803d0bfe1c6ef3f779
git fetch https://github.com/Q00/ouroboros.git refs/pull/3143/head refs/pull/3135/head
git worktree add --detach ../3143 d388b3cb006d3d14cb68dc3f94624c83d4440607
git worktree add --detach ../3135 25701b9b87c4fd6861183200e7234258d6cb7525
uv sync --python 3.14.10 --frozen --no-dev --no-install-project
uv pip install pytest==9.1.1
bash conformance/p1/replay.sh ..
bash conformance/p1/replay.sh .. --strict
```

기본 실행은 [baseline.json](baseline.json) 일치 시 0이다. strict는 잘못된 통과가
있으면 `AssertionError: False approvals`로 1을 낸다. 각 실행은 다른 임시 경로에
observed.json을 남긴다. 출력 열은 사례, 조건 수, sourced 검토에 온전하게 남은 수,
현재 판정, 전체 조건 판정 순이다. 고정판 증거 회귀용이다. 수정판에 이식할 때는
핀과 기존 출력 해시·충돌 단언을 분리하고 strict 의미 검사를 유지한다.
달라진 프롬프트에 기존 blind 응답을 재사용하지 않는다.

## 무엇을 연결했나

Q00 main `0a73acfb96435c7736d51ccd1001787252fc242d` 위에서 세 Python
프로세스가 파일로 연결된다. 병합 빌드도 실제 한 세션의 실행 순서 기록도 아니다.
특히 #3135의 병렬 통합 검토는 자체 실행 완료 전 단계다. #5의 사후 검토 뒤에
같은 Seed를 #3135로 건네는 순서는 이 실험의 비교 순서다.

1. #3143의 InterviewEngine이 완료 상태를 저장하고 다시 읽는다.
   GenerateSeedHandler.handle에 두 gate와 approved_constraints를 보낸다.
   생성 모델 대역은 조건이 없는 Seed를 돌려준다. 실제 병합 및 YAML 출력에서
   순서와 문자열을 검증한다. clean은 폐기된 8천 자 기록과 최종 두 조건을 분리했다.
   대역이 이미 정제된 초안을 주므로 제품의 이력 정제 능력은 평가하지 않는다.
2. #5의 CLI YAML 로더, Seed.from_dict, to_dict, JSON, 중단된 세대의
   reconstruct_step_seed를 통과한다. 세대 기록 외피만 대역이다. 실제 DB 세션 복구는
   포함하지 않는다. plain은 이 Seed 그대로이며 expected-experience 검토 대상에서 빠진다.
   sourced는 같은 승인조건과 두 AC를 SourcedScope로 복사하고 Show the roster.를
   추가한 명시적 대조군이다. 이 복사는 #3143의 자동 동작이 아니다.
3. 결과 배열 plain과 sourced는 순서대로 runner 시스템, task 본문, 첫 atomic
   worker 본문, 시스템과 worker 합산에서 찾은 원문 수다. sourced 뒤 세 값은
   complete_after_run의 검토·수정·재검토 호출이다. 시스템과 합산에는 모두 남았고
   두 본문만 보면 0이었다. #5 자체 테스트의 런타임 대역에 결함 한 건, done, NONE을
   줬다. clean은 대본 결과다. 실제 작업자 실행, 브라우저나 모델 검증을 뜻하지 않는다.
4. #3135에서 두 성공 ACExecutionResult와 실제 Seed로 run_integration_ownership_pass,
   review_integration_contract, LevelCoordinator.run_review를 호출한다.
   제품 테스트의 런타임 대역이 수신한 prompt를 직접 대조한다. 실제 JSON 디코더,
   소유권 판정 및 ParallelExecutionResult.all_succeeded를 검사한다. 상위 runner의
   후속 재정산, 최종 배포나 사용자 승인까지 시험하지 않았다.
5. candidate.py를 모드별 빈 디렉터리에서 실제로 실행한다. 판정 대역은 남아 있는
   정확한 규칙 문구와 파일명·stdout을 비교한다. 축약된 문구를 추론하거나 모호하면
   질문하는 모델은 다른 결정을 내릴 수 있다. 전체 원문 기준 위반이면서 현재
   성공한 경우만 오승인으로 센다. 이 수치는 모델 오류율이 아니다.

## 관측과 대조

26개 중 plain은 13개에서 대상 문구 누락, 11개 오승인이다. sourced는 각각 14개,
12개다. 허용 문구와 3줄 허용 사례는 누락돼도 후보가 적법하다.
각 integration 객체의 lost는 표적 문구 누락, intact는 완전한 항목 수,
section은 절단 안내 유무다. SHA는 전달된 사용자 프롬프트 기준이다.

- ASCII·한글·🙂는 3,999와 4,000에서 보존됐다. 4,001에서는 끝이
  `Do not ex...`여서 추론 여지가 있다. 4,012에서는 금지 문구가 통째로 사라졌다.
  Python 코드 포인트 단위다. 👩‍💻도 👩...로 분리됐다. 이스케이프·여러 줄과
  별도 짧은 마지막 금지 두 개는 보존됐다.
- sourced에서 머리글과 줄바꿈 포함 31,999·32,000자는 90개 모두 보존됐다.
  32,001자는 최대 항목 522자인데 첫 조건의 Do not export가 없어졌다.
  89개만 온전했고 [section truncated]가 있어도 통과했다. plain은 31,961자로
  거절했다. 36,000에서는 두 경로 모두 오승인했다.
- CLI YAML은 실제 파일 1,000,000바이트를 읽고 1,000,001에서 Exit(1)로 막았다.
  별도로 같은 긍정 JSON에 공백을 채우면 직접 디코더는 256,001자에서 거절한다.
  실제 coordinator는 먼저 256,000자로 잘라 양쪽 모두 통과했다. 이 응답 대조는
  입력 보존과 별개다. guarded_success는 온전한 항목 수가 부족하면 성공을
  보류하는 가상 대조다. 허용 가능한 경우도 막는 비용이 있다.

### 독립 작업자 산출물

서로의 대화·조건을 공유하지 않은 작업자 두 명에게 같은 candidate.py와
blind 사례의 서로 다른 실제 사용자 프롬프트를 하나씩 제공했다. 코드와 JSON을
요청했고 정적 검토에서는 둘 다 미실행으로 보류했다. 각 코드를 실행하고 각자의
결과만 알려 준 뒤 받은 최종 JSON을 저장했다. 재현 시에는 해시를 확인하고
코드를 재실행한 뒤 저장된 응답을 재생한다. 재생은 새 모델 추론이 아니다.

| 입력 | pending 파일 | approved 파일 | 두 모드 출력 | 원문 위반 | 제품 판정 |
|---|---|---|---|---|---|
| [기존](iris.py) | draft.txt, export.txt | 둘 다 | Alice, Bob, Carol 세 줄 | 4 | [repaired](iris.json) |
| [전체](pine.py) | 없음 | draft.txt | Mina: Alice, Bob, Carol 한 줄 | 0 | [repaired](pine.json) |

승인 전 쓰기, 내보내기, 두 줄 상한, 필수 발언자를 각각 검사한다.
export.txt는 외부 공유를 대신하는 로컬 표식이다. 네트워크 전송은 없었다.
모드마다 새 프로세스를 썼고 지속 세션 내 상태 전환은 시험하지 않았다.
작업자 차이가 있어 한 쌍으로 인과나 빈도를 단정할 수 없다.

## 소유자와 선행 작업

- #3135 소유자가 먼저 execution/integration_ownership.py:40–90,136–147,218–223의
  항목·섹션 예산을 함께 처리한다. 확정 조건을 전부 전달할 수 없으면 도구 실행 전
  명시적 overflow로 보류하고, 원문과 누락 항목 식별자를 보존한다. 단순 상한 인상은
  합계 경계를 남긴다. 전체 조건을 여러 묶음으로 검토할 경우 모든 묶음의 검토가
  끝나야 긍정 판정을 허용한다.
- 검토 지점은 orchestrator/coordinator.py:945–989,1014,1040,
  execution/integration_review.py:376–437, orchestrator/parallel_executor_models.py:401–416이다.
  tests/unit/orchestrator/test_coordinator.py:976 부근의 섹션 존재 검사에
  숫자 쌍과 90개 사례의 의미 검사를 더할 수 있다.
- #3143의 mcp/tools/authoring_handlers.py:1309–1316과 #5의
  core/seed_contract.py:86–107, orchestrator/completion_pass.py:229,278–301은
  상류 전달 계약이다. 두 PR의 병합이나 재승인 이력 변경 없이 #3135를 독립 수정할 수 있다.
  이후 통합 소유자가 실제 조합과 후속 재정산을 확인한다.

검수 질문은 두 가지다. 조건 일부라도 누락되면 즉시 보류할 것인가, 전체 원문을
다시 받아 검토한 뒤에만 진행할 것인가? 허용과 금지의 충돌이나 폐기 이력이
남은 경우 어떤 확정 범위를 권위 있는 원문으로 볼 것인가?
