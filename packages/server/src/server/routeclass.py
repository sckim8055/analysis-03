"""T-54 (N1): 모든 경로의 분류 — ``light`` 또는 ``heavy``.

- ``light``: 스냅숏·업로드 내용을 풀지 않고 자료 크기에 비례하는 일을 하지 않는다 (작은 DB 읽기·쓰기만). 계정 모드에서는
  API 부모 프로세스의 요청 스레드에서 돈다.
- ``heavy``: 그 밖의 모든 것 (스냅숏을 풀거나 표본을 확정하거나 결과를 풀어 표·파일을 만드는 것). 계정 모드에서는 하위
  프로세스 묶음(server.heavy)에서 돈다 (시간 한도를 넘으면 그 프로세스를 죽임).

표에 없는 경로는 **heavy** 로 다룬다 (안전한 쪽). ``tests/test_t54_routes.py`` 가 앱의 모든 경로가 표에 있는지 확인한다
(새 경로를 더하고 분류하지 않으면 실패). 계정 모드에서 light 요청 안에서 스냅숏을 불러오면 server.data.load_snapshot 이
``heavy_in_light_route`` 로 거절한다 (분류 실수를 실행 중에도 막음).

light 로 둔 경로의 근거 (자료 크기와 무관한 일)
- 프로젝트 목록·만들기·이름·지우기 (지우기는 DB 의 CASCADE), 스냅숏 목록 (메타데이터), 문서 읽기·버전 목록, 저장된 계획 읽기,
  작업 상태·취소, 가설 수동 판정·기준 (가설 문서만 읽음), 인증·관리 경로, 정적 화면.
- ``POST …/uploads``: 본문을 받아 암호화해 저장하고 읽기 작업을 넣기만 한다. 계정 모드에서는 읽기가 끝나기를 기다리지
  않고 구조(역할 제안·문제 검사)를 계산하지 않는다 — 언제나 202, 화면은 ``GET …/uploads/{id}`` (heavy) 로 확인한다.
  (받은 바이트를 암호화하는 일은 업로드 크기에 비례하지만 한도(계정 모드 업로드 크기) 안의 AES-GCM 한 번이다.)
- 구글 시트 업로드는 내려받기만 부모에서 한다 (크기·시간 한도: dataprep.limits.GSHEET_*).
"""

from __future__ import annotations

import re

LIGHT = "light"
HEAVY = "heavy"

_P = "/api/v1/projects/{project_id}"

ROUTE_CLASSES: dict[tuple[str, str], str] = {
    # ---- 시스템 ----
    ("GET", "/api/v1/health"): LIGHT,
    ("POST", "/api/v1/session"): LIGHT,
    ("GET", "/api/v1/legal"): LIGHT,
    ("GET", "/api/v1/templates"): LIGHT,
    ("GET", "/api/v1/meta"): LIGHT,
    ("GET", "/robots.txt"): LIGHT,
    ("GET", "/"): LIGHT,
    ("GET", "/{path:path}"): LIGHT,
    # ---- 프로젝트 ----
    ("GET", "/api/v1/projects"): LIGHT,
    ("POST", "/api/v1/projects"): LIGHT,
    ("GET", _P): LIGHT,
    ("PATCH", _P): LIGHT,
    ("DELETE", _P): LIGHT,
    ("GET", _P + "/workspace"): HEAVY,  # 단계 상태: 스냅숏 두 개 비교·계획 신선도 (스냅숏을 풀 수 있음)
    ("PUT", _P + "/workspace"): HEAVY,  # 응답이 같은 단계 상태
    # ---- 자료 ----
    ("POST", _P + "/uploads"): LIGHT,
    ("GET", _P + "/uploads"): HEAVY,  # 업로드마다 작업·감사 기록을 훑음 (기록 수에 비례)
    ("GET", _P + "/uploads/{upload_id}"): HEAVY,  # 구조 = 원자료 스냅숏을 풀어 다시 계산
    ("GET", _P + "/snapshots"): LIGHT,
    ("GET", _P + "/snapshots/{snapshot_id}"): HEAVY,
    ("GET", _P + "/snapshots/{snapshot_id}/rows"): HEAVY,
    ("POST", _P + "/snapshots/{snapshot_id}/changes"): HEAVY,
    ("POST", _P + "/snapshots/{snapshot_id}/changes/impact"): HEAVY,
    ("POST", _P + "/snapshots/{snapshot_id}/confirm-sample"): HEAVY,
    ("GET", _P + "/snapshots/{snapshot_id}/profile"): HEAVY,
    ("GET", _P + "/snapshots/{snapshot_id}/categories"): HEAVY,
    ("GET", _P + "/snapshots/{snapshot_id}/code-suggestion"): HEAVY,
    ("GET", _P + "/snapshots/{snapshot_id}/export.xlsx"): HEAVY,
    # ---- 문서 ----
    ("GET", _P + "/docs/{kind}"): LIGHT,
    ("PUT", _P + "/docs/{kind}"): HEAVY,  # mapping 검사 = 표본 확정 (스냅숏을 풂)
    ("GET", _P + "/docs/{kind}/versions"): LIGHT,
    ("GET", _P + "/docs/mapping/export.xlsx"): HEAVY,
    ("POST", _P + "/mapping/suggest"): HEAVY,
    # ---- 모형·가설 ----
    ("POST", _P + "/model/match"): HEAVY,
    ("POST", _P + "/model/hypotheses"): HEAVY,
    ("POST", _P + "/hypotheses/evaluate"): HEAVY,
    ("POST", _P + "/hypotheses/{hypothesis_id}/override"): LIGHT,
    ("POST", _P + "/hypotheses/{hypothesis_id}/criterion"): LIGHT,
    # ---- 분석·계획 ----
    ("POST", _P + "/analyses"): HEAVY,  # 표본 확정 + 범주 수 검사
    ("GET", _P + "/runs/{run_id}"): HEAVY,  # 결과 바이트를 풀어 검증
    ("GET", _P + "/runs/{run_id}/tables"): HEAVY,
    ("GET", _P + "/runs/{run_id}/spss-layout"): HEAVY,
    ("GET", _P + "/runs/{run_id}/spss-layout.xlsx"): HEAVY,
    ("GET", _P + "/jobs/{job_id}"): LIGHT,
    ("POST", _P + "/jobs/{job_id}/cancel"): LIGHT,
    ("POST", _P + "/plan"): HEAVY,
    ("GET", _P + "/plan"): LIGHT,
    ("POST", _P + "/plan/run"): HEAVY,
    ("GET", _P + "/plan/status"): HEAVY,  # 문서가 바뀌었으면 계획을 다시 만들어 비교 (표본을 풂)
    ("GET", _P + "/plan/runs"): HEAVY,
    ("GET", _P + "/plan/analyses/{analysis_id}/tables"): HEAVY,
    ("POST", _P + "/efa/suggest"): HEAVY,
    # ---- 내보내기 ----
    ("POST", _P + "/exports/tables.xlsx"): HEAVY,
    ("POST", _P + "/exports/tables.docx"): HEAVY,
    ("POST", _P + "/exports/repro.zip"): HEAVY,
    ("POST", _P + "/exports/report.docx"): HEAVY,
    ("POST", _P + "/exports/report.xlsx"): HEAVY,
    ("POST", _P + "/exports/plan-repro.zip"): HEAVY,
    # ---- 인증 (처리기는 짧은 DB 일과 비밀번호 해시 — 해시는 server.accounts.passwords 의 문 아래) ----
    ("GET", "/api/v1/auth/config"): LIGHT,
    ("POST", "/api/v1/auth/signup"): LIGHT,
    ("POST", "/api/v1/auth/resend-verification"): LIGHT,
    ("POST", "/api/v1/auth/verify/peek"): LIGHT,
    ("POST", "/api/v1/auth/password/reset/peek"): LIGHT,
    ("POST", "/api/v1/auth/verify"): LIGHT,
    ("POST", "/api/v1/auth/login"): LIGHT,
    ("POST", "/api/v1/auth/code/request"): LIGHT,
    ("POST", "/api/v1/auth/code/login"): LIGHT,
    ("POST", "/api/v1/auth/password/reset-request"): LIGHT,
    ("POST", "/api/v1/auth/password/reset"): LIGHT,
    ("GET", "/api/v1/auth/me"): LIGHT,
    ("PATCH", "/api/v1/auth/me"): LIGHT,
    ("DELETE", "/api/v1/auth/me"): LIGHT,
    ("POST", "/api/v1/auth/password/change"): LIGHT,
    ("POST", "/api/v1/auth/reauth"): LIGHT,
    ("POST", "/api/v1/auth/logout"): LIGHT,
    ("POST", "/api/v1/auth/logout-all"): LIGHT,
    # ---- 관리 ----
    ("GET", "/api/v1/admin/users"): LIGHT,
    ("POST", "/api/v1/admin/users/{user_id}/disable"): LIGHT,
    ("POST", "/api/v1/admin/users/{user_id}/enable"): LIGHT,
    ("PUT", "/api/v1/admin/users/{user_id}/quotas"): LIGHT,
    ("GET", "/api/v1/admin/usage"): LIGHT,
    ("GET", "/api/v1/admin/settings"): LIGHT,
    ("PUT", "/api/v1/admin/settings"): LIGHT,
    ("GET", "/api/v1/admin/audit"): LIGHT,
    ("POST", "/api/v1/admin/invites"): LIGHT,
    ("GET", "/api/v1/admin/invites"): LIGHT,
    ("POST", "/api/v1/admin/invites/{invite_id}/revoke"): LIGHT,
}


def _compile(template: str) -> re.Pattern:
    out, pos = [], 0
    for m in re.finditer(r"\{([^}:]+)(:path)?\}", template):
        out.append(re.escape(template[pos:m.start()]))
        out.append(".*" if m.group(2) else "[^/]+")
        pos = m.end()
    out.append(re.escape(template[pos:]))
    return re.compile("^" + "".join(out) + "$")


_HEAVY_PATTERNS: dict[str, list[re.Pattern]] = {}
_LIGHT_PATTERNS: dict[str, list[re.Pattern]] = {}
for (_m, _t), _c in ROUTE_CLASSES.items():
    (_HEAVY_PATTERNS if _c == HEAVY else _LIGHT_PATTERNS).setdefault(_m, []).append(_compile(_t))


def classify(method: str, path: str) -> str:
    """요청의 분류. heavy 경로 하나라도 맞으면 heavy, light 경로가 맞으면 light, 아무것도 맞지 않으면 heavy
    (표에 없는 경로 — 앱도 404·405 로 답하지만 안전한 쪽으로)."""
    m = method.upper()
    if m == "HEAD":
        m = "GET"
    if any(p.match(path) for p in _HEAVY_PATTERNS.get(m, ())):
        return HEAVY
    if any(p.match(path) for p in _LIGHT_PATTERNS.get(m, ())):
        return LIGHT
    return HEAVY


def is_heavy(method: str, path: str) -> bool:
    return classify(method, path) == HEAVY


__all__ = ["HEAVY", "LIGHT", "ROUTE_CLASSES", "classify", "is_heavy"]
