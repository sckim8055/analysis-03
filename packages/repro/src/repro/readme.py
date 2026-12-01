"""README.txt (한국어) 본문.

README 는 실행되지 않는 안내문이지만 사용자 문자열은 settings.json 과 같게 제어 문자를 지운
값만 쓴다. 절대 경로·사용자 이름·기계 이름은 넣지 않는다.
"""

from __future__ import annotations

from repro.literals import safe_text

# F10: 작업 폴더 지정 명령의 꼴과 규칙 (README 와 analysis.sps 맨 앞 주석이 같은 줄을 쓴다; repro.package).
# 따옴표 없이 실행해 모든 명령이 실패한 일이 있어 작은따옴표와 마지막 마침표를 꼴 그대로 보인다.
CD_FORM = "CD 'C:\\폴더 경로'."
CD_RULE = "작은따옴표와 마지막 마침표가 꼭 있어야 합니다 (경로에 공백·한글이 있어도 됩니다)"

_TEXT_BYTES = 500

TYPE_NAMES = {
    "frequencies": "빈도분석 (FREQUENCIES)",
    "descriptives": "기술통계 (DESCRIPTIVES)",
    "correlations": "상관분석 (CORRELATIONS)",
    "reliability": "신뢰도 (RELIABILITY)",
    "examine": "정규성 검토 (EXAMINE)",
    "ttest_independent": "독립표본 t 검정 (T-TEST GROUPS)",
    "ttest_paired": "대응표본 t 검정 (T-TEST PAIRS)",
    "oneway": "일원분산분석 (ONEWAY)",
    "crosstabs": "교차분석 (CROSSTABS)",
    "regression": "위계적 회귀 (REGRESSION)",
    "moderated_regression": "조절 위계적 회귀 (AGGREGATE 평균중심화 + REGRESSION)",
    "factor": "탐색적 요인분석 (FACTOR)",
    "harman": "Harman 단일요인 검정 (FACTOR, 회전 없음)",
    "process": "PROCESS",
}


def _t(text: object) -> str:
    return "" if text is None else safe_text(str(text), _TEXT_BYTES)


RESULT_HASH_NOTE = [
    "결과 해시: 우리 엔진 결과 JSON 의 내용 해시 (statcore.serialize.result_hash). 계산 환경 기록",
    "(engine.environment: 파이썬·numpy·scipy 버전, 운영체제)은 빼고 해시하므로, 같은 입력이면 어느 컴퓨터에서",
    "계산해도 같은 값입니다. 서버에 저장된 결과 바이트의 해시(result_sha256, 환경 기록 포함)와는 다를 수 있습니다.",
]


def readme_text(*, engine_version, generated_at, sample_hash, n, aliases, analyses, uses_process,
                notice=()) -> str:
    lines = [
        "analysis-03 재현 패키지",
        "=======================",
        "",
        "이 패키지는 우리 엔진이 계산한 분석을 SPSS 22 + PROCESS 4.3.1 에서 그대로 다시 실행해",
        "같은 숫자가 나오는지 직접 확인하기 위한 것입니다.",
        "",
        f"- 엔진 버전: {engine_version}",
        f"- 생성 시각: {generated_at}",
        f"- 분석 표본: n = {n}, 표본 해시 {sample_hash}",
        "",
        "들어 있는 파일",
        "--------------",
        "- data.sav      : 확정된 분석 표본 (변수 이름은 v0001 같은 별칭, 변수 라벨에 원래 이름과 라벨)",
        "- analysis.sps  : 분석 신택스 (역문항 뒤집기·척도 점수 계산을 신택스로 보여 줍니다)",
        "- settings.json : 모든 분석 옵션, 해시, seed, 별칭 표",
        "- README.txt    : 이 안내문",
        "",
        "실행 방법",
        "---------",
        "1) 압축을 풀고 data.sav, analysis.sps 를 한 폴더에 둡니다.",
    ]
    if uses_process:
        lines += [
            "2) 가지고 계신 PROCESS 4.3.1 의 process.sps 를 같은 폴더에 복사합니다.",
            "   (process.sps 는 이 패키지에 들어 있지 않습니다. PROCESS 배포 파일을 쓰세요.)",
        ]
    else:
        lines += ["2) (이 패키지에는 PROCESS 분석이 없으므로 process.sps 는 필요 없습니다.)"]
    lines += [
        "3) SPSS 22 에서 analysis.sps 를 엽니다. 한글 라벨이 깨지지 않도록 SPSS 가 유니코드 모드여야 합니다.",
        "   (신택스의 SHOW VERSION LOCALE UNICODE 결과에서 확인할 수 있습니다.)",
        "4) 신택스 창 맨 위에 작업 폴더를 지정하는 CD 명령 한 줄을 직접 입력하고, 그 줄만 먼저 실행합니다.",
        "   꼭 아래 꼴 그대로 씁니다:",
        "",
        "       " + CD_FORM,
        "",
        "   " + CD_RULE + ".",
        "   C:\\폴더 경로 자리에 위 폴더의 경로를 넣습니다 (탐색기 주소 표시줄의 경로를 복사해 붙여 넣으면 됩니다).",
        "   따옴표가 없거나 끝의 마침표가 없으면 이 줄이 실패하고, 그 뒤의 모든 명령이 파일을 찾지 못해 실패합니다.",
        "   (analysis.sps 맨 앞의 주석에도 같은 줄이 있습니다.)",
        "5) 전체 선택(Ctrl+A) 후 실행(Ctrl+R) 합니다. 부트스트랩이 있으면 몇 분 걸릴 수 있습니다.",
        "6) 결과 뷰어의 숫자를 우리 결과와 비교합니다. 각 분석 앞의 주석에 분석 id 와 결과 해시가 있습니다.",
        "",
        "주의",
        "----",
        "- 신택스는 별칭만 씁니다. 원래 변수 이름·라벨은 아래 표와 변수 라벨, settings.json 에 있습니다.",
        "- 집단별 분석은 SPLIT FILE 대신 DATASET COPY 후 SELECT IF 로 한 집단만 남겨 실행합니다.",
        "- PROCESS 부트스트랩 결과는 seed 가 같아야 같은 값이 나옵니다 (seed 는 신택스와 settings.json 에 있음).",
        "- 부트스트랩 값(BootSE, BootLLCI, BootULCI)은 우리 결과와 PROCESS 결과가 완전히 같지 않습니다.",
        "  난수 생성 방식이 서로 달라 같은 seed 라도 다른 재표본이 뽑히기 때문이며, 차이는 부트스트랩",
        "  표본오차 범위(대개 소수 셋째~넷째 자리)입니다. 부트스트랩이 아닌 값은 표시 자릿수까지 같아야 합니다.",
        "",
        "별칭 표",
        "-------",
    ]
    for c in aliases["columns"]:
        label = f" — {_t(c['label'])}" if c["label"] else ""
        lines.append(f"{c['alias']}  {_t(c['name'])}{label}")
    for r in aliases["reversed"]:
        lines.append(f"{r['alias']}  {_t(r['item'])} 역코딩 ({r['item_alias']} 를 뒤집은 값)")
    for s in aliases["scores"]:
        lines.append(f"{s['alias']}  점수 {_t(s['name'])} = 평균({', '.join(s['item_aliases'])})")
    lines += ["", "분석 목록", "---------"]
    for a in analyses:
        kind = TYPE_NAMES.get(a["request"]["type"], a["request"]["type"])
        lines.append(f"- {a['id']}: {kind}")
        if a["title"]:
            lines.append(f"    제목: {_t(a['title'])}")
        if a["group"] is not None:
            lines.append(f"    집단: {_t(a['group']['variable'])} ({a['group']['alias']}) = {a['group']['value']!r}")
        lines.append(f"    결과 해시: {a['result_hash']}")
    lines += ["", *RESULT_HASH_NOTE]
    if notice:
        lines += ["", "이 패키지에 넣지 않은 분석 (재실행 필요·미실행)", "------------------------------------------"]
        lines += [f"- {_t(x)}" for x in notice]
    lines.append("")
    return "\n".join(lines)
