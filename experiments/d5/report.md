# D5 공개 재현 • 실제 승인 없음

## 정정 전 (생성기 대역 A–F)

~~~yaml
goal: Build a local report exporter.
acceptance_criteria:
- A report can be exported.
- The exported file opens offline.
constraints:
- Use Python 3.12.
- Export CSV only.
- Keep logs for 30 days.
- Email each report.
- Encrypt exports and sign exports.
- Do not upload reports.
~~~

## 외부 승인표 • 수기 예시 (G–N은 요청 순서)

|ID|원문|판정|승인 문장|근거|
|---|---|---|---|---|
|A|Use Python 3.12.|유지|Use Python 3.12.|출력 변경과 양립|
|B|Export CSV only.|대체|—|G가 CSV 전용을 명시적으로 교체|
|C|Keep logs for 30 days.|대체|—|H가 보존 기간을 정정|
|D|Email each report.|철회|—|I가 발송 의무 해제. 금지로 바꾸지 않음|
|E|Encrypt exports and sign exports.|부분 철회|Encrypt exports.|J에 따라 암호화만 유지|
|F|Do not upload reports.|유지|Do not upload reports.|기존 업로드 금지와 로컬 출력 양립|
|G|CSV 전용을 JSON 전용으로 바꿔 주세요.|정정|Export JSON only.|B의 새 형식만 채택|
|H|Change log retention from 30 days to 7 days.|정정|Keep logs for 7 days.|C의 새 기간만 채택|
|I|이메일 발송 요구는 철회합니다.|철회 지시|—|D 처리 근거|
|J|서명만 철회하고 암호화는 유지하세요.|부분 철회 지시|—|E 처리 근거|
|K|보고서를 업로드하지 마세요.|의미중복|—|이 예시에서 사람이 F와 같은 범위로 간주|
|L|Include a timestamp.|추가|Include a timestamp.|새 시각 표시 요구|
|M|Compress every export.|보류|—|N과 상충|
|N|압축하지 마세요.|보류|—|M과 상충. 순서는 승인 증거가 아님|

**HOLD** M/N 미결. 이 상태의 실행 Seed와 프롬프트는 생성하지 않는다.

## 별도 가상 투표 • M 채택, N 기각

예시 검토자가 압축을 선택했다고 가정한다. 이후 결과는 이 분기만 해당한다.

## 폐기·정정 원문 기록 (외부 전용)

- B [대체] Export CSV only. → G가 CSV 전용을 명시적으로 교체
- C [대체] Keep logs for 30 days. → H가 보존 기간을 정정
- D [철회] Email each report. → I가 발송 의무 해제. 금지로 바꾸지 않음
- E [부분 철회] Encrypt exports and sign exports. → J에 따라 암호화만 유지
- G [정정] CSV 전용을 JSON 전용으로 바꿔 주세요. → B의 새 형식만 채택
- H [정정] Change log retention from 30 days to 7 days. → C의 새 기간만 채택
- I [철회 지시] 이메일 발송 요구는 철회합니다. → D 처리 근거
- J [부분 철회 지시] 서명만 철회하고 암호화는 유지하세요. → E 처리 근거
- K [의미중복] 보고서를 업로드하지 마세요. → 이 예시에서 사람이 F와 같은 범위로 간주
- N [가상 투표에서만 기각] 압축하지 마세요. → M 선택

## #3143 후보 • 실행 금지

~~~yaml
goal: Build a local report exporter.
task_type: code
brownfield_context:
  project_type: greenfield
  context_references: []
  existing_patterns: []
  existing_dependencies: []
constraints:
- Use Python 3.12.
- Export CSV only.
- Keep logs for 30 days.
- Email each report.
- Encrypt exports and sign exports.
- Do not upload reports.
- Encrypt exports.
- Export JSON only.
- Keep logs for 7 days.
- Include a timestamp.
- Compress every export.
acceptance_criteria:
- description: A report can be exported.
  semantic_ac_key: ac_aa70fe16ca881006
- description: The exported file opens offline.
  semantic_ac_key: ac_72caef9c7839c2e7
ontology_schema:
  name: SessionSettledContract
  description: Requirements the session already settled, crystallized without an interview. Every entry is verbatim host-supplied material — no LLM composed any part of this Seed.
  fields: []
evaluation_principles:
- name: settled_requirements
  description: Evaluate only the session-settled requirements.
  weight: 1.0
exit_conditions:
- name: settled_requirements_met
  description: All session-settled requirements are satisfied.
  criteria: Every listed acceptance criterion passes.
metadata:
  seed_id: seed_d50000000000
  version: 1.0.0
  created_at: '2026-01-01T00:00:00Z'
  ambiguity_score: 0.2
  interview_id: session-context
  parent_seed_id: null
  generation_mode: normal
  degraded: false
  unresolved_slots: []
  recovery_reason: null
~~~

## 정제 Seed • #3135 왕복

~~~yaml
goal: Build a local report exporter.
task_type: code
brownfield_context:
  project_type: greenfield
  context_references: []
  existing_patterns: []
  existing_dependencies: []
constraints:
- Use Python 3.12.
- Encrypt exports.
- Do not upload reports.
- Export JSON only.
- Keep logs for 7 days.
- Include a timestamp.
- Compress every export.
acceptance_criteria:
- description: A report can be exported.
  semantic_ac_key: ac_aa70fe16ca881006
- description: The exported file opens offline.
  semantic_ac_key: ac_72caef9c7839c2e7
ontology_schema:
  name: SessionSettledContract
  description: Requirements the session already settled, crystallized without an interview. Every entry is verbatim host-supplied material — no LLM composed any part of this Seed.
  fields: []
evaluation_principles:
- name: settled_requirements
  description: Evaluate only the session-settled requirements.
  weight: 1.0
exit_conditions:
- name: settled_requirements_met
  description: All session-settled requirements are satisfied.
  criteria: Every listed acceptance criterion passes.
metadata:
  seed_id: seed_d50000000000
  version: 1.0.0
  created_at: '2026-01-01T00:00:00Z'
  ambiguity_score: 0.2
  interview_id: session-context
  parent_seed_id: null
  generation_mode: normal
  degraded: false
  unresolved_slots: []
  recovery_reason: null
~~~

## 최종 coordinator review prompt

~~~text
Review the results of Level 0 parallel AC execution.

## Level 0 Results


## File Conflicts Detected
- `(assembled product)` modified by: AC 1, AC 2

## Whole Product Integration Contract
Goal
Build a local report exporter.

Constraints
- Use Python 3.12.
- Encrypt exports.
- Do not upload reports.
- Export JSON only.
- Keep logs for 7 days.
- Include a timestamp.
- Compress every export.

Acceptance criteria
- A report can be exported.
- The exported file opens offline.

## Integration Review
Review the complete assembled product across all slices. Verify entrypoints,
cross-slice imports and wiring, shared state and configuration, and the
end-to-end user flow. Repair any seam mismatch you find with the available
editing tools, then report the changes in the JSON response.
Set integration_passed to the JSON boolean true only after verifying the assembled
product works. Set it to false if verification is incomplete or issues remain.
Explain the decision in review_summary.


## Your Tasks
1. Read the conflicting files using the Read tool
2. Run `git diff` if needed to understand changes
3. If edits from different ACs conflict, resolve them using the Edit tool
4. Provide your review as a structured JSON response:

```json
{
  "integration_passed": false,
  "review_summary": "Brief analysis of the level results",
  "fixes_applied": ["Description of fix 1", "..."],
  "warnings_for_next_level": ["Warning 1 for next ACs", "..."],
  "conflicts_resolved": ["(assembled product)"]
}
```

Return exactly one JSON object, either bare or in one fenced block labeled json. Do not add prose before or after it, or any additional blocks.

~~~
