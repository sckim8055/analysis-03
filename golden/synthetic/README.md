# 합성 골든 세트 (golden/synthetic/)

컴퓨터로 만든 **가짜 설문 응답**과, 그 데이터를 SPSS 22 + PROCESS 4.3.1 로 분석한
결과를 모아 둔 곳이다. 실제 응답자가 한 명도 없으므로 공개 저장소에 두고 CI 에서
쓸 수 있다. `tools/check_no_data.py` 는 이 폴더 안의 .sav/.spv 만 허용한다.

## 여기에 절대 넣으면 안 되는 것

- **실제 응답 데이터**(실제 설문 .sav/.xlsx/.csv 등)와 그 분석 결과(.spv).
  실제 데이터 기반 골든셋은 `golden/real/` 에 두며, 그 폴더는 `.gitignore` 로 커밋이 막혀 있다.
- **개인 정보가 들어간 파일**: 개인 로컬 폴더 경로, 사람 이름, 계정 이름 등.
  .spv 는 실행한 신택스(CD 줄 포함)와 데이터 파일 전체 경로를 결과 안에 기록하므로,
  가짜 데이터의 결과라도 그대로 넣으면 개인 경로가 공개된다 (아래 "결과 파일" 참고).

## 파일 목록

| 파일 | 내용 |
|---|---|
| `generate.py` | 두 데이터 세트를 만드는 생성기 (시드 고정). 원본 `gen.py` 정리본 |
| `s1/syn_a.sav` | S1 데이터: 가짜 응답 320명, 7점 척도 25문항, 역문항 `xa3`·`m4` (원자료에 뒤집힌 채 저장), 집단 변수 `gender`·`agegrp`·`region`, 정규성 확인용 `nrm1`~`nrm3` |
| `s1/golden_s1.sps` | S1 분석 신택스: 요인분석, 신뢰도, 기술통계·상관·정규성, t검정·분산분석·교차분석, 회귀, PROCESS 여러 모델 |
| `s2/syn_b.sav` | S2 데이터: 가짜 응답 60명, 5점 척도 11문항, 높은 공선성, 집단 변수 `grp`·`g3` (10명 집단 포함) |
| `s2/golden_s2.sps` | S2 분석 신택스: 소표본·다중공선성 경우 |
| `s3/golden_s3.sps` | PROCESS `/save=1` 로 부트스트랩 추정값을 저장하는 시험 신택스 (syn_a.sav 사용, 아직 실행하지 않음) |
| `s3/check3_*`, `s3/expected_*.json` | 검증 묶음 3 (아래 "검증 묶음 3·4") |
| `s4/check4_*`, `s4/expected_*.json` | 검증 묶음 4 (아래 "검증 묶음 3·4") |

### 결과 파일 (.spv) — 아직 넣지 않음

사용자가 SPSS 22 로 만든 `golden_s1_result.spv`, `golden_s2_result.spv` 가 있지만
**이 저장소에는 아직 넣지 않았다.** 두 파일 안(zip 구성 파일의 출력 로그와 각 절차의
"참고" 표)에 원본 신택스의 CD 줄과 데이터 파일 전체 경로가 그대로 기록되어 있고,
그 경로에 개인 폴더 이름이 들어 있기 때문이다. 경로를 지운 결과 파일을 다시 받거나
처리 방법이 정해지면 `s1/`, `s2/` 에 넣는다. 넣을 때는
`tests/test_synthetic_golden.py` 의 .spv 검사(개인 경로 문자열 검색)가 통과해야 한다.

`s3/golden_s3.sps`(부트스트랩 추정값 저장 시험)는 아직 결과가 없다. `s3/` 폴더의 결과(`expected_*.json`)는
같은 폴더에 둔 검증 묶음 3 의 것이다 (T-51).

## 검증 묶음 3·4 (S3·S4, T-51)

analysis-03 의 재현 패키지(repro)를 `syn_a.sav` 로 만들어 사용자가 SPSS 22 + PROCESS 4.3.1 에서 실행한 결과다.
데이터가 합성이므로 기대값을 커밋한다. **결과 .spv 와 패키지 빌드 스크립트는 커밋하지 않는다** (.spv 의 로그에
실행한 사람의 개인 폴더 경로가 들어 있음).

| 파일 | 내용 |
|---|---|
| `check{3,4}_requests.json` | 패키지를 만든 요청 목록 (분석 id, 요청, 집단 선택, 점수 정의) |
| `check{3,4}_analysis.sps` | 패키지의 `analysis.sps` 바이트 그대로 (CD 줄 없음; 사용자가 실행 때 맨 위에 직접 넣은 CD 줄은 여기에 없음) |
| `check{3,4}_settings.json` | 패키지의 `settings.json` 바이트 그대로 (별칭 표 v0001·r0001·s0001 …, 생성된 변수 이름) |
| `expected_spss.json`, `expected_process.json` | `tools/golden/extract_spv.py` 로 뽑은 기대값. 표·실행마다 신택스 주석의 분석 id (`analysis`) |

- 묶음 3: C01 Harman, C02 요인분석, C03 신뢰도, C04 기술통계, C05 상관, C06 대응표본 t (CI .9 — 엔진 미지원),
  C07 독립표본 t, C08 위계 회귀, C09–C11 조절 회귀 (C10·C11 은 gender 1·2 집단 안 중심화), C12·C13 집단 선택
  PROCESS 모형 1·7, B01–B20 같은 모형 4 (/stand=1) 를 시드 1001–1020 으로 20번.
- 묶음 4: D001–D064 PROCESS 모형 4·6·1·2·3·5·7·8·14·15·58·59·83·85·92 (연속·이분·다범주 W, center=2,
  공변량 유무), R001·R002 Baron–Kenny (REGRESSION 3개씩), R003 회귀, R004·R005 gender 집단별 회귀, R006 Harman.
- 다시 만들기 (패키지 파일은 `tests/test_golden_bundles.py` 가 요청 목록으로 repro 를 다시 돌려 바이트 비교):

```
python tools/golden/extract_spv.py check3.spv --out-dir golden/synthetic/s3 --sps golden/synthetic/s3/check3_analysis.sps
python tools/golden/extract_spv.py check4.spv --out-dir golden/synthetic/s4 --sps golden/synthetic/s4/check4_analysis.sps
```

`s3/` 에는 .sps 가 둘이라 `--sps` 를 꼭 준다. 추출 도구는 쓰기 전에 개인 경로 흔적(드라이브 문자 경로,
개인 폴더 표지 문자열 `PRIVATE_MARKERS`, 경로를 준 CD 명령)을 검사하고 있으면 아무 파일도 쓰지 않는다. 같은 검사를
`tests/test_golden_bundles.py` 가 `golden/` 아래 모든 파일에 한다 (예외: S1·S2·S3 신택스의 중립 자리표시자
`CD` 줄과 이 문서의 그 설명).

## 만든 방법

1. `generate.py`(원본 `gen.py`)로 `syn_a.sav`, `syn_b.sav` 를 만들었다.
   시드는 S1 `20261129`, S2 `20261130` (`numpy.random.default_rng`).
2. 사용자가 S1·S2 .sps 를 SPSS 22 + PROCESS 4.3.1 에서 실행하고 결과 뷰어를 .spv 로 저장했다.

### 신택스와 원본의 차이

커밋된 .sps 는 사용자가 실행한 원본 신택스와 **CD 줄만 다르다.** 원본 CD 줄에는
개인 로컬 폴더 경로가 있어서, 그 줄을 다음 두 줄로 바꿨다.

```
* 아래 경로를 syn_a.sav 와 process.sps 가 들어 있는 폴더로 바꾸세요.
CD 'C:\golden'.
```

(S2 는 주석의 파일 이름이 `syn_b.sav`.) 명령 내용은 그 밖에 한 글자도 바꾸지 않았다.
단, 원본 `golden_s1.sps` 는 줄바꿈이 섞여 있었다 (대부분 LF, 두 줄만 CRLF).
저장소에서는 세 파일 모두 CRLF 로 통일했다. SPSS 는 두 방식을 똑같이 읽으므로
분석 내용에는 영향이 없다.

.sps 는 UTF-8 BOM + CRLF 를 유지해야 한다 (`.gitattributes` 에서 `*.sps text eol=crlf`,
BOM 은 git 이 바꾸지 않는다). 편집기에서 저장할 때 BOM 이 빠지지 않게 주의한다.

## 실행 방법 (SPSS)

1. `syn_a.sav`(또는 `syn_b.sav`), 해당 .sps, PROCESS 의 `process.sps` 를 한 폴더에 둔다.
2. .sps 의 `CD 'C:\golden'.` 을 그 폴더 경로로 바꾼다.
3. 전체 선택(Ctrl+A) 후 실행(Ctrl+R). S3 는 S1 실행 뒤에 실행한다.

## 다시 만들기·확인

저장소 루트에서:

```
uv run python golden/synthetic/generate.py --check
```

생성기가 만든 값과 커밋된 .sav 의 값을 모든 열·모든 행에서 비교한다 (같으면 종료 코드 0).
같은 검사가 `tests/test_synthetic_golden.py` 에도 있다.

.sav 파일로 다시 쓰려면 `--out 폴더` 를 준다. 기존 파일과 커밋된 파일에는 쓰지 않는다
(`--overwrite` 를 주면 `--out` 폴더의 기존 파일만 덮어쓴다).
`pyreadstat.write_sav` 가 pandas 데이터프레임을 요구하는데 pandas 는 이 프로젝트의
의존성이 아니므로, **프로젝트 가상환경에서는 `--out` 이 동작하지 않는다.**
pandas 가 있는 별도 환경에서만 쓸 수 있다.

생성 논리(시드, 난수 호출 순서, 식)는 고치지 말 것. 값이 달라지면 SPSS 결과와 맞지 않게 된다.
