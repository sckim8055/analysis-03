# tools/golden — .spv 에서 골든 기대값 뽑기

`extract_spv.py` 는 SPSS 22 (한국어 UI) 결과 파일(.spv)을 읽어 **셀 단위 기대값**을
JSON 으로 쓰는 관리자용 도구다. 비교 실행기(다음 티켓)와 CI 는 이 JSON 만 읽는다.
.spv 자체는 개인 경로가 들어 있어 저장소에 넣지 않는다.

## 실행

```
python tools/golden/extract_spv.py golden_s1_result.spv --out-dir golden/synthetic/s1
python tools/golden/extract_spv.py golden_s2_result.spv --out-dir golden/synthetic/s2
python tools/golden/extract_spv.py check3.spv --out-dir golden/synthetic/s3 --sps golden/synthetic/s3/check3_analysis.sps
python tools/golden/extract_spv.py check4.spv --out-dir golden/synthetic/s4 --sps golden/synthetic/s4/check4_analysis.sps
```

| 옵션 | 뜻 |
|---|---|
| `--out-dir DIR` | `expected_spss.json`, `expected_process.json` 을 쓸 폴더 (필수) |
| `--sps FILE` | process 명령을 읽을 신택스. 생략하면 `DIR` 안의 `*.sps` 하나 |
| `--pspp-output PATH` | GNU PSPP `pspp-output` 실행 파일 (기본: PATH 에서 찾음) |
| `--no-display` | pspp-output 없이 실행 (SPSS 셀의 `display` 가 빠짐) |

- 표준 라이브러리만 쓴다. `pspp-output` 은 `display` 를 붙일 때만 필요하다
  (사용자 Windows PC 와 CI 에는 없음. 개발 샌드박스에서만 실행).
- 실행이 끝나면 표·셀 수, display 유무, PROCESS 실행별 블록 수와 파싱 못 한 줄 수를 출력한다.
- 같은 입력으로 두 번 실행하면 바이트가 똑같은 파일이 나온다 (시각·경로를 쓰지 않음).

## 동작

### 1. 구조 파일

.spv 는 zip 이다. `outputViewer*.xml` 을 번호 순서(=뷰어 순서)로 읽는다.
최상위 `heading` 하나가 명령 그룹 하나이며 `commandName` 이 언어와 무관한 영문 명령 이름이다
(`Factor Analysis`, `Regression`, `Matrix` …). `command_index` 는 같은 명령 그룹이
파일에서 몇 번째인지(1부터), `subtype_index` 는 그 그룹 안에서 같은 `subType` 표가
몇 번째인지다 (EXAMINE BY, CROSSTABS 는 한 그룹에 같은 종류 표가 여러 개).

**읽지 않는 것**: `Notes`(노트) 표, 로그, 제목, "활성 데이터 세트" 등 PROCESS 출력이 아닌
텍스트, 도표(Q-Q 도표 등). 노트 표와 로그에는 개인 폴더 경로가 들어 있다.

### 2. SPSS 표 → `expected_spss.json`

표 값은 `*_lightTableData.bin` (light detail member) 을 PSPP 개발자 문서
(`info pspp-dev`, "SPV Light Detail Member Format") 의 문법대로 **직접** 읽는다.
셀 값은 파일에 저장된 IEEE-754 double 그대로이므로 모든 셀이 `"exact": true` 다.
(티켓의 '6자리 dump 값으로 double 을 찾는' 혼합 방식은 쓰지 않았다. 셀 레코드를 문법대로
읽으면 셀 인덱스와 double 이 바로 짝지어지므로 후보가 여러 개인 경우가 생기지 않는다.)

- 셀 인덱스는 차원 순서대로 `index = n_i × index + x_i` 로 풀어 각 차원의 잎 범주를 찾는다.
- `row` / `col` / `layer` 는 그 축의 차원을 바깥 → 안쪽 순서로, 각 차원 안에서는
  (병합되지 않은) 그룹 이름 → 잎 이름 순서로 이어 붙인 표시 이름이다.
  열·층 축은 '차원 이름 표시'가 켜진 차원의 이름도 넣는다 (예: 성분 행렬의 `구성요소`,
  탐색 케이스 처리 요약의 `케이스`). 열 머리 위에 실제로 표시되기 때문이다.
  행 축의 차원 이름(예: 회귀 모형 요약의 `모형`)은 모서리에 표시되므로 넣지 않는다.
  빈 이름은 넣지 않는다.
- 각주 표시(`[a]` 등)는 이름과 값에서 떼어 `footnotes`(값에 붙은 것),
  `label_footnotes`(행·열 이름에 붙은 것), `title_footnotes`(제목) 에 둔다.
- 문자열 셀, 빈 셀, 시스템 결측(SYSMIS) 셀은 넣지 않는다. 숫자가 하나도 없는 표는
  `cells: []` 로 남는다.
- 셀 순서는 층 → 행 → 열 (행 우선) 의 표시 순서, 표 순서는 파일 순서다.

`display` 는 `pspp-output dump --members=<멤버>` 가 그리는 격자(`layer 0:` 아래)에서
가져온다. 격자의 행 이름·열 머리를 위와 같은 규칙(빈 칸·연속 중복 제거, 각주 표시 제거)
으로 키를 만들어 셀과 짝짓는다. 즉 **display 는 이 도구의 셀 주소 계산과 독립된 경로**
(PSPP 의 표 배치)로 붙는다. 테스트는 `value` 를 `display` 의 소수 자릿수로 반올림한 값이
`display` 와 마지막 자리 1 단위 안에서 같은지 모든 셀에 대해 확인한다.
dump 머리 부분(dataset, datafile 경로 등)은 읽지 않는다.

### 3. PROCESS → `expected_process.json`

PROCESS 출력은 `Matrix` 명령 그룹의 텍스트 항목(HTML, 고정폭 글꼴)이다. `<br>` 를 줄바꿈으로,
`&nbsp;` 를 공백으로 바꾼 뒤 줄 단위로 해석한다. 배너
`**** PROCESS Procedure for SPSS Version 4.3.1 ****` 하나가 실행 하나이고,
`------ END MATRIX -----` 뒤는 버린다.

- 건너뛰는 출력 (`skipped_runs` 에 이유를 적음):
  - `process.sps` 를 불러올 때의 안내 출력 (`PROCESS is now ready for use.`)
  - 모형 없이 오류만 낸 실행 (`ERROR: You must specify a model number…`).
    S1·S2 신택스의 `* P. PROCESS …` 주석이 `P.` 의 마침표에서 끝나 버려서, 뒤의
    `PROCESS — …` 가 인자 없는 process 명령으로 실행된 것이다.
- 남은 실행을 .sps 의 `process` 명령과 순서대로 짝짓는다. 명령이 여러 줄이면 이어 붙이고
  공백을 하나로 줄인다. 짝마다 명령의 `model`, `y`, `x` 와 출력 머리의 `Model`, `Y`, `X`
  가 같은지 확인하고 다르면 멈춘다. 명령 수와 실행 수가 달라도 멈춘다.
- `info`: 출력 머리의 `Model : 4`, `Y : yv`, `Covariates: xb xc`, `Sample Size: 320`,
  `Custom Seed: …` 등. `model`, `n` 은 여기서 숫자로 옮긴 것.
- 블록: 열 이름 줄 하나 + 숫자 행 여러 개. 행은 `라벨 + 숫자들` 또는 `숫자들` 이고
  숫자 개수가 열 이름 개수와 같아야 한다 (`% below`, `% above` 는 열 이름 하나로 셈).
  - `section`: `*` 줄로 나뉜 큰 구역. `OUTCOME VARIABLE: med`, `TOTAL EFFECT MODEL`,
    `TOTAL, DIRECT, AND INDIRECT EFFECTS OF X ON Y`, `DIRECT AND INDIRECT EFFECTS OF X ON Y`.
    첫 구역(모형 정보, 범주형 W 코딩표가 여기 나옴)은 `HEADER`.
    `TOTAL EFFECT MODEL` 아래의 `OUTCOME VARIABLE:` 줄은 구역 이름을 바꾸지 않는다.
  - `heading`: 바로 앞의 제목 줄 (`Model Summary`, `Model`, `Indirect effect(s) of X on Y:` …).
    `INDIRECT EFFECT:` 와 다음 줄의 경로는 합쳐서 `INDIRECT EFFECT: xa -> med -> yv`.
  - `context`: `INDIRECT EFFECT: …` 아래에 다른 제목으로 나온 블록(예: `Index of moderated
    mediation…`)이 어느 간접효과 경로에 속하는지.
  - `occurrence`: 한 실행 안에서 같은 (section, heading) 이 몇 번째인지.
  - `bootstrap: true`: 열 이름에 `BootSE`, `BootLLCI`, `BootULCI` 가 있는 블록.
  - 행의 `text` 는 출력된 토큰 그대로(4자리 비교용), `values` 는 그 float.
- `product_terms`: `Product terms key:` 아래의 `Int_1 : med x wv` 등 (구역별).
- `notes`: `ANALYSIS NOTES AND ERRORS` 구역의 줄. `:` 로 끝나는 줄은 다음 줄과 합친다
  (`Level of confidence … output: 95.0000`, `NOTE: The following variables were mean centered
  prior to analysis: wv med`).
- 어디에도 넣지 못한 줄은 그 실행의 `unparsed` 에 모은다 (조용히 버리지 않음).
  4자리 소수가 든 줄은 제목으로 쓰지 않고 `unparsed` 로 보낸다.

### 4. 분석 id (재현 패키지 신택스)

신택스에 repro 패키지 형식의 주석 `* 분석 <id> 결과 해시 …` 가 있으면 그 뒤의 출력 명령(FACTOR, REGRESSION,
RELIABILITY, DESCRIPTIVES, CORRELATIONS, T-TEST, process …)에 그 id 를 붙인다. 명령 그룹 이름별로 k 번째 명령 ↔
k 번째 명령 그룹(`command_index` = k), k 번째 process 명령 ↔ k 번째 실행으로 짝짓고, 수가 다르거나 출력 여부를
모르는 명령이 있으면 멈춘다. 결과: SPSS 표와 PROCESS 실행의 `analysis` 키. 주석이 없는 신택스(S1·S2)에는 아무것도
붙이지 않으므로 출력이 이전과 같다.

### 5. 개인 정보 검사

쓰기 전에 두 JSON 의 텍스트에서 드라이브 문자 경로(`X:\` `X:/`), '내 드라이브', 'Papers', 경로를 준 `CD` 명령을
찾고(`private_findings`), 하나라도 있으면 아무 파일도 쓰지 않고 멈춘다. `tests/test_golden_bundles.py` 가 같은
함수로 `golden/` 아래 모든 파일을 검사한다.

## 한계

- light 표 버전 3 만 실제 파일로 확인했다 (버전 1 분기는 문법대로 썼지만 시험하지 않음).
  legacy 표(`*_tableData.bin` + XML)는 읽지 않고 건너뛴다 (S1·S2 에는 없음).
- 층(layer) 차원이 있는 표는 S1·S2 에 없어 `layer` 는 모두 빈 목록이다.
  층이 있는 표의 dump 격자 짝짓기는 시험하지 않았다.
- `display` 는 PSPP 가 SPSS 형식(F, PCT, DATE …)을 그린 결과다. SPSS 화면과 다른
  예외가 있을 수 있다 (S1·S2 에서는 반올림 검사 실패 0). 날짜 셀(SHOW 의 버전 표)은
  display 가 숫자가 아니라서 반올림 검사에서 빠진다.
- 범주 이름의 숫자(예: `1.00`)는 이 도구가 F/COMMA/PCT 형식만 흉내 내어 그린다.
  S1·S2 에서는 모든 셀이 PSPP 격자와 이름으로 짝지어졌으므로 이름이 일치함을 확인했다.
- PROCESS 해석 규칙은 S1·S2 에 나온 모형(1, 2, 3, 4, 5, 6, 7, 8, 14, 15, 58, 59, 83, 85, 92)의
  출력 형태에 맞춘 것이다 (S3·S4 의 /contrast=1, /stand=1, /mcw=1 + center=2, 공변량 출력도 파싱 못 한 줄 0개). 다른 옵션(`/plot`, `/contrast`, `/covmy` …)의 출력은
  `unparsed` 로 떨어질 수 있으니 실행 후 출력되는 '파싱 못 한 줄' 수를 확인한다.
