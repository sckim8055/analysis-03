"""문장 틀 (한곳에서 검토·수정한다).

규칙
- 학술 문체 (~하였다, ~나타났다). 인과를 과장하는 표현은 쓰지 않는다
  ('영향을 미치는 것으로 나타났다' 까지만 쓴다).
- 틀에는 수를 직접 쓰지 않는다. 수는 모두 근거가 있는 조각(결과 셀, options, 설정)으로 채운다
  (interpret.paragraph.fill 이 틀 속 숫자를 거부한다).
- ``{이름}`` 은 채울 칸, ``{이름:은}`` 은 그 뒤에 조사(은/는, 이/가, 을/를, 과/와, 으로/로, 이었/였,
  이며/며)를 붙이라는 뜻, ``{_t}`` 처럼 밑줄로 시작하는 칸은 기울임 통계 기호다.
- 유의성을 말하는 문장(Statement)은 SIG_MARKERS / NS_MARKERS / UNDETERMINED_MARKERS 중 판정에 맞는
  표현만 포함한다 (테스트가 판정과 문장의 일치를 이 표현으로 확인한다).
"""

SIG_MARKERS = ("통계적으로 유의하였", "통계적으로 유의하여", "통계적으로 유의한")
NS_MARKERS = ("통계적으로 유의하지 않",)
UNDETERMINED_MARKERS = ("판단할 수 없",)

# ---------------------------------------------------------------------------
# 공통
# ---------------------------------------------------------------------------

# 값이 없을 때 (추측하지 않는다)
VALUE_MISSING = "{what}의 값을 결과에서 구할 수 없어 통계적 유의성을 판단할 수 없었다."
RESULT_ERROR = "{what:은} 분석 오류로 계산되지 않았다(오류 코드: {codes})."
AND_PAIR = "{a:과} {b}"

# 방향 이름
DIRECTION_POS = "정(+)의"
DIRECTION_NEG = "부(-)의"

# ---------------------------------------------------------------------------
# 가설 판정 문장
# ---------------------------------------------------------------------------

HYP_ADOPTED = "따라서 가설 {id:은} 채택되었다."
HYP_REJECTED = "따라서 가설 {id:은} 기각되었다."
# 판정 notes (interpret.verdict 가 Verdict.notes 에 그대로 남긴다)
NOTE_OPPOSITE_DIRECTION = "가설과 반대 방향으로 유의"
NOTE_DIRECTION_NOT_APPLIED = "여러 집단 대비의 지수를 함께 판정하므로 가설의 기대 방향은 적용하지 않았다"

HYP_REJECTED_OPPOSITE = (
    "효과는 통계적으로 유의하였으나 가설과 반대 방향으로 나타났으므로(가설과 반대 방향으로 유의), "
    "가설 {id:은} 기각되었다(연구자의 검토가 필요하다)."
)

# 매개 판정 기준 (매개 가설의 판정 문장은 쓴 기준을 밝힌다)
CRITERION_BOOTSTRAP = "부트스트랩 {conf}% 신뢰구간 기준"
CRITERION_BOOTSTRAP_NOCONF = "부트스트랩 신뢰구간 기준"
CRITERION_SOBEL = "Sobel 검정 기준"
CRITERION_BARON_KENNY = "Baron과 Kenny의 단계별 판정 기준"
HYP_ADOPTED_BY = "따라서 {criterion}에 따라 가설 {id:은} 채택되었다."
HYP_REJECTED_BY = "따라서 {criterion}에 따라 가설 {id:은} 기각되었다."
HYP_REJECTED_OPPOSITE_BY = (
    "{criterion}에 따르면 효과는 통계적으로 유의하였으나 가설과 반대 방향으로 나타났으므로"
    "(가설과 반대 방향으로 유의), 가설 {id:은} 기각되었다(연구자의 검토가 필요하다)."
)
HYP_PENDING_BY = "가설 {id:은} {criterion:으로} 판정하는 데 필요한 결과를 확인할 수 없어 보류되었다."
HYP_CRITERION_UNAVAILABLE = (
    "가설 {id:은} {criterion:으로} 판정하도록 지정되었으나 결과에 그 기준의 값이 없어 보류되었다"
    "(다른 기준으로 대신 판정하지 않았다)."
)

# 다범주 조절변수: 지수 행이 여럿인 조절된 매개 가설 (결정표 D15)
MULTI_INDEX_PAIR = "{group}인 집단과 {ref}인 기준 집단"
MULTI_INDEX_PAIR_NOREF = "{group}인 집단과 기준 집단"
MULTI_INDEX_SIG = "{path} 경로에서 {pairs} 간 조건부 간접효과의 차이(조절된 매개지수)는 통계적으로 유의하였다."
MULTI_INDEX_NS = "{path} 경로에서 {pairs} 간 조건부 간접효과의 차이(조절된 매개지수)는 통계적으로 유의하지 않았다."
MULTI_INDEX_ANY_ADOPTED = "집단 대비 중 하나 이상의 조절된 매개지수가 유의하면 채택하는 기준에 따라 가설 {id:은} 채택되었다."
MULTI_INDEX_ANY_REJECTED = "유의한 집단 대비가 없으므로, 집단 대비 중 하나 이상의 조절된 매개지수가 유의하면 채택하는 기준에 따라 가설 {id:은} 기각되었다."
MULTI_INDEX_ALL_ADOPTED = "모든 집단 대비의 조절된 매개지수가 유의하면 채택하는 기준에 따라 가설 {id:은} 채택되었다."
MULTI_INDEX_ALL_REJECTED = "모든 집단 대비의 조절된 매개지수가 유의하면 채택하는 기준에 따라 가설 {id:은} 기각되었다."
MULTI_INDEX_MANUAL = (
    "조절된 매개지수가 집단 대비마다 여럿이고 연구자가 직접 판정하도록 지정하였으므로, "
    "가설 {id:은} 보류되었다(사용자 판정)."
)
MULTI_INDEX_DIRECTION = "다만 " + NOTE_DIRECTION_NOT_APPLIED + "."

# 경로를 가설마다 따로 추정했을 때의 표 주석 (interpret.sentences.separate_estimation_note)
SEPARATE_ESTIMATION_NOTE = "경로를 따로 추정한 결과이며 한 모형으로 동시에 추정한 값과 다를 수 있음"
HYP_PARTIAL = "따라서 가설 {id:은} 부분채택되었다."
HYP_PENDING = "가설 {id:은} 판정에 필요한 결과를 확인할 수 없어 보류되었다."
HYP_PENDING_CHILDREN = "가설 {id:은} 하위 가설 {children}의 판정이 보류되어 보류되었다."
HYP_PENDING_NO_INDEX = (
    "이 모형에서는 조절된 매개지수가 산출되지 않으므로, 가설 {id}의 채택 여부는 위에 제시한 조건부 "
    "간접효과를 바탕으로 연구자가 직접 판정한다(사용자 판정, 보류)."
)
HYP_OVERRIDE = " 이 판정은 연구자가 직접 정한 것이다(사용자 판정; 자동 판정: {auto}, 사유: {reason})."

# ---------------------------------------------------------------------------
# 신뢰도
# ---------------------------------------------------------------------------

REL_INTRO = "측정도구의 내적 일관성 신뢰도를 확인하기 위해 Cronbach's {_alpha}를 산출하였다."
REL_SCALE = "{scale}의 신뢰도는 {alpha:으로} 나타났다."
REL_MISSING = "{scale}의 신뢰도는 결과에서 값을 구할 수 없었다."
REL_ITEM_RAISE = "다만 {item} 문항을 제외하면 {scale}의 신뢰도가 {alpha:으로} 높아지는 것으로 나타났다."

# ---------------------------------------------------------------------------
# 탐색적 요인분석
# ---------------------------------------------------------------------------

EFA_INTRO = "측정도구의 타당성을 확인하기 위해 주성분 분석과 베리맥스 회전을 이용한 탐색적 요인분석을 실시하였다."
EFA_INTRO_UNROTATED = "측정도구의 타당성을 확인하기 위해 주성분 분석을 이용한 탐색적 요인분석을 실시하였다."
EFA_KMO_SIG = "표본 적합성을 나타내는 KMO 값은 {kmo:이었}고, Bartlett의 구형성 검정 결과는 통계적으로 유의하였다({bartlett})."
EFA_KMO_NS = "표본 적합성을 나타내는 KMO 값은 {kmo:이었}고, Bartlett의 구형성 검정 결과는 통계적으로 유의하지 않았다({bartlett})."
EFA_FACTORS_EIGEN = "고유값이 {criterion}보다 큰 요인을 기준으로 {k}개의 요인이 추출되었으며, 추출된 요인의 누적 설명 분산은 {cum}%였다."
EFA_FACTORS_FIXED = "요인 수를 {k}개로 지정하여 추출한 결과, 추출된 요인의 누적 설명 분산은 {cum}%였다."
EFA_LOW = "{items} 문항은 어느 요인에도 요인 적재량 {thr} 이상으로 적재되지 않았다({detail})."
EFA_CROSS = "{items} 문항은 둘 이상의 요인에 요인 적재량 {thr} 이상으로 교차 적재되었다({detail})."
EFA_CLEAN = "모든 문항은 하나의 요인에만 요인 적재량 {thr} 이상으로 적재되었다."
HARMAN_BELOW = (
    "공통방법편의를 확인하기 위해 Harman의 단일요인 검정을 실시한 결과, 회전하지 않은 첫 번째 요인이 "
    "설명하는 분산은 {pct}%로 기준({thr}%)보다 작아 단일 요인이 대부분의 분산을 설명하지는 않는 것으로 나타났다."
)
HARMAN_ABOVE = (
    "공통방법편의를 확인하기 위해 Harman의 단일요인 검정을 실시한 결과, 회전하지 않은 첫 번째 요인이 "
    "설명하는 분산은 {pct}%로 기준({thr}%) 이상이어서 공통방법편의의 가능성을 배제할 수 없다."
)

# ---------------------------------------------------------------------------
# 기술통계와 정규성
# ---------------------------------------------------------------------------

DESC_SUMMARY = "주요 변수의 평균과 표준편차는 {list:으로} 나타났다."
NORM_RANGE = "정규성을 확인한 결과 왜도는 {skew_min}~{skew_max}, 첨도는 {kurt_min}~{kurt_max}의 범위였다."
NORM_OK = "모든 변수가 왜도 절댓값 {skew_lim}, 첨도 절댓값 {kurt_lim}의 기준을 넘지 않아 정규분포 가정에 큰 문제가 없는 것으로 판단하였다."
NORM_VIOLATE = "{vars:은} 왜도 절댓값 {skew_lim} 또는 첨도 절댓값 {kurt_lim}의 기준을 넘어 정규분포 가정을 충족하지 않을 수 있다."
NORM_MISSING = "{vars}의 왜도 또는 첨도는 결과에서 구할 수 없어 정규성을 판단하지 않았다."

# ---------------------------------------------------------------------------
# 상관
# ---------------------------------------------------------------------------

CORR_INTRO = "주요 변수 간의 관계를 확인하기 위해 Pearson 상관분석을 실시하였다."
CORR_PAIR = "{a:과} {b}"
CORR_POS = "{pairs} 간에는 통계적으로 유의한 정적 상관이 나타났다."
CORR_NEG = "{pairs} 간에는 통계적으로 유의한 부적 상관이 나타났다."
CORR_POS_ONE = "{pairs} 간에는 통계적으로 유의한 정적 상관이 나타났다."
CORR_NS = "{pairs} 간의 상관은 통계적으로 유의하지 않았다."

# ---------------------------------------------------------------------------
# 집단 차이
# ---------------------------------------------------------------------------

GROUP_STATS = "{label}({stats})"

TT_INTRO = "{group}에 따른 {dv}의 차이를 검증하기 위해 독립표본 {_t} 검정을 실시하였다."
TT_LEVENE_EQUAL = "Levene의 등분산 검정 결과 등분산 가정이 충족되어({levene}) 등분산을 가정한 결과를 보고하였다."
TT_LEVENE_WELCH = "Levene의 등분산 검정 결과 등분산 가정이 충족되지 않아({levene}) Welch의 {_t} 검정 결과를 보고하였다."
TT_LEVENE_MISSING = "Levene의 등분산 검정 결과를 구할 수 없어 보고할 검정 행을 정할 수 없었으므로 집단 차이의 통계적 유의성을 판단할 수 없었다."
TT_SIG = "분석 결과, {a:과} {b} 간 {dv}의 차이는 통계적으로 유의하였으며({stats}), {hi}의 {dv:이} {lo}보다 높았다."
TT_SIG_NODIR = "분석 결과, {a:과} {b} 간 {dv}의 차이는 통계적으로 유의하였다({stats})."
TT_NS = "분석 결과, {a:과} {b} 간 {dv}의 차이는 통계적으로 유의하지 않았다({stats})."

PT_INTRO = "{a:과} {b}의 차이를 검증하기 위해 대응표본 {_t} 검정을 실시하였다."
PT_SIG = "분석 결과, {a:과} {b}의 차이는 통계적으로 유의하였으며({stats}), {hi:이} {lo}보다 높았다."
PT_SIG_NODIR = "분석 결과, {a:과} {b}의 차이는 통계적으로 유의하였다({stats})."
PT_NS = "분석 결과, {a:과} {b}의 차이는 통계적으로 유의하지 않았다({stats})."

AN_INTRO = "{group}에 따른 {dv}의 차이를 검증하기 위해 일원분산분석을 실시하였다."
AN_GROUPS = "집단별 평균과 표준편차는 {list:으로} 나타났다."
AN_LEVENE_EQUAL = "Levene의 등분산 검정 결과 등분산 가정이 충족되어({levene}) {_F} 검정과 Scheffé 사후검정 결과를 보고하였다."
AN_LEVENE_WELCH = "Levene의 등분산 검정 결과 등분산 가정이 충족되지 않아({levene}) Welch의 {_F} 검정과 Games-Howell 사후검정 결과를 보고하였다."
AN_LEVENE_MISSING = "Levene의 등분산 검정 결과를 구할 수 없어 보고할 검정을 정할 수 없었으므로 집단 차이의 통계적 유의성을 판단할 수 없었다."
AN_SIG = "분석 결과, {group}에 따른 {dv}의 차이는 통계적으로 유의하였다({stats})."
AN_NS = "분석 결과, {group}에 따른 {dv}의 차이는 통계적으로 유의하지 않았다({stats})."
AN_POSTHOC = "{test} 사후검정 결과, {order}의 차이를 보였다."
AN_POSTHOC_NONE = "{test} 사후검정 결과, 평균 차이를 보인 집단 쌍은 없었다."
POSTHOC_SCHEFFE = "Scheffé"
POSTHOC_GH = "Games-Howell"

CHI_INTRO = "{a:과} {b}의 관련성을 검증하기 위해 교차분석을 실시하였다."
CHI_SIG = "분석 결과, 두 변수 간의 관련성은 통계적으로 유의하였다({stats})."
CHI_NS = "분석 결과, 두 변수 간의 관련성은 통계적으로 유의하지 않았다({stats})."
CHI_WARN = "다만 기대빈도가 {five} 미만인 셀이 {count}개({pct}%)로 기준({limit}%)을 넘어 카이제곱 검정 결과의 해석에 주의가 필요하다."
CHI_SOME = "기대빈도가 {five} 미만인 셀은 {count}개({pct}%)였다."

# ---------------------------------------------------------------------------
# 회귀
# ---------------------------------------------------------------------------

HR_INTRO = "{dv}에 대한 예측변수의 영향을 검증하기 위해 위계적 회귀분석을 실시하였다."
HR_STEP_FIRST_SIG = "{step}단계에서 {vars:을} 투입한 결과, 모형은 통계적으로 유의하였다({stats})."
HR_STEP_FIRST_NS = "{step}단계에서 {vars:을} 투입한 결과, 모형은 통계적으로 유의하지 않았다({stats})."
HR_STEP_NEXT_SIG = "{step}단계에서 {vars:을} 추가로 투입한 결과, 설명력의 증가는 통계적으로 유의하였다({stats})."
HR_STEP_NEXT_NS = "{step}단계에서 {vars:을} 추가로 투입한 결과, 설명력의 증가는 통계적으로 유의하지 않았다({stats})."
HR_COEF_INTRO = "최종 모형인 {step}단계의 회귀계수를 살펴본 결과는 다음과 같다."
COEF_SIG = "{x:은} {y}에 통계적으로 유의한 {dir} 영향을 미치는 것으로 나타났다({stats})."
COEF_NS = "{x:이} {y}에 미치는 영향은 통계적으로 유의하지 않았다({stats})."
HR_VIF_OK = "다중공선성을 확인한 결과 분산팽창지수(VIF)는 {vmin}~{vmax}의 범위로 기준값 {vlim}보다 작았다."
HR_VIF_HIGH = "다중공선성을 확인한 결과 분산팽창지수(VIF)가 기준값 {vlim} 이상인 변수({vars})가 있어 해석에 주의가 필요하다."
HR_DW = "잔차의 독립성을 확인하기 위한 Durbin-Watson 통계량은 {dw:이었}다."

MR_INTRO = "{x:과} {w}의 상호작용항을 {step}단계에 투입하여 {w}의 조절효과를 검증하였다."
MR_SIG_SINGLE = "상호작용항이 {y}에 미치는 영향은 통계적으로 유의하여({stats}) {w}의 조절효과가 확인되었다."
MR_NS_SINGLE = "상호작용항이 {y}에 미치는 영향은 통계적으로 유의하지 않아({stats}) {w}의 조절효과는 확인되지 않았다."
MR_SIG_MULTI = "상호작용항 투입에 따른 설명력의 증가는 통계적으로 유의하여({stats}) {w}의 조절효과가 확인되었다."
MR_NS_MULTI = "상호작용항 투입에 따른 설명력의 증가는 통계적으로 유의하지 않아({stats}) {w}의 조절효과는 확인되지 않았다."
MR_R2 = "상호작용항을 투입한 {step}단계의 설명력 변화량은 {dr2:이었}다."

# ---------------------------------------------------------------------------
# Baron–Kenny, Sobel
# ---------------------------------------------------------------------------

BK_INTRO = "{x:과} {y}의 관계에서 {m}의 매개효과를 검증하기 위해 Baron과 Kenny의 단계별 매개회귀분석을 실시하였다."
BK_STEP_SIG = "{step}단계에서 {pred:은} {out}에 통계적으로 유의한 {dir} 영향을 미치는 것으로 나타났다({stats})."
BK_STEP_NS = "{step}단계에서 {pred:이} {out}에 미치는 영향은 통계적으로 유의하지 않았다({stats})."
BK_REDUCED = "{x}의 계수는 {step_b}단계의 {before}에서 {step_c}단계의 {after:으로} 감소하였다."
BK_NOT_REDUCED = "{x}의 계수는 {step_b}단계의 {before}에 비해 {step_c}단계에서 {after:으로} 감소하지 않았다."
BK_RESULT_SIG = "따라서 단계별 판정 기준에 따라 {m}의 매개효과는 통계적으로 유의하였으며, 매개 유형은 {type:이었}다."
BK_RESULT_NS = "따라서 단계별 판정 기준에 따라 {m}의 매개효과는 통계적으로 유의하지 않았다."
SOBEL_SIG = "Sobel 검정 결과, 간접효과({effect})는 통계적으로 유의하였다({stats})."
SOBEL_NS = "Sobel 검정 결과, 간접효과({effect})는 통계적으로 유의하지 않았다({stats})."

# ---------------------------------------------------------------------------
# PROCESS
# ---------------------------------------------------------------------------

PROCESS_MED_INTRO = "{x:과} {y}의 관계에서 {ms}의 매개효과를 검증하기 위해 PROCESS macro Model {model:을} 이용하여 분석하였다."
PROCESS_MOD_INTRO = "{x:과} {y}의 관계에서 {ws}의 조절효과를 검증하기 위해 PROCESS macro Model {model:을} 이용하여 분석하였다."
PROCESS_MODMED_INTRO = (
    "{x:과} {y}의 관계에서 {ms}의 매개효과가 {ws}에 따라 달라지는지 검증하기 위해 "
    "PROCESS macro Model {model:을} 이용하여 분석하였다."
)
PROCESS_BOOT = "간접효과의 유의성은 {boot}회의 부트스트랩으로 구한 {conf}% 신뢰구간으로 판단하였다."
PROCESS_NO_BOOT = "부트스트랩을 실시하지 않아 간접효과의 부트스트랩 신뢰구간은 산출되지 않았다."
PROCESS_COEF_SIG = COEF_SIG
PROCESS_COEF_NS = COEF_NS
PROCESS_DIRECT_SIG = "{x:이} {y}에 미치는 직접효과는 통계적으로 유의하였다({stats})."
PROCESS_DIRECT_NS = "{x:이} {y}에 미치는 직접효과는 통계적으로 유의하지 않았다({stats})."
PROCESS_TOTAL_SIG = "{x:이} {y}에 미치는 총효과는 통계적으로 유의하였다({stats})."
PROCESS_TOTAL_NS = "{x:이} {y}에 미치는 총효과는 통계적으로 유의하지 않았다({stats})."
PATH_ARROW = " → "
PROCESS_IND_SIG = (
    "{path} 경로의 간접효과는 {effect}이며, {conf}% 부트스트랩 신뢰구간 {ci}에 {zero:이} 포함되지 않아 "
    "통계적으로 유의하였다."
)
PROCESS_IND_NS = (
    "{path} 경로의 간접효과는 {effect}이며, {conf}% 부트스트랩 신뢰구간 {ci}에 {zero:이} 포함되어 "
    "통계적으로 유의하지 않았다."
)
PROCESS_IND_TOTAL = "총 간접효과"
PROCESS_TOTAL_IND_SIG = (
    "총 간접효과는 {effect}이며, {conf}% 부트스트랩 신뢰구간 {ci}에 {zero:이} 포함되지 않아 통계적으로 유의하였다."
)
PROCESS_TOTAL_IND_NS = (
    "총 간접효과는 {effect}이며, {conf}% 부트스트랩 신뢰구간 {ci}에 {zero:이} 포함되어 통계적으로 유의하지 않았다."
)
PROCESS_SOBEL_SIG = "{path} 경로의 간접효과는 정규이론 검정(Sobel) 결과 통계적으로 유의하였다({stats})."
PROCESS_SOBEL_NS = "{path} 경로의 간접효과는 정규이론 검정(Sobel) 결과 통계적으로 유의하지 않았다({stats})."
PROCESS_IND_NO_BOOT = (
    "{path} 경로의 간접효과는 부트스트랩을 실시하지 않아 부트스트랩 신뢰구간 기준으로 통계적 유의성을 "
    "판단할 수 없었다."
)
PROCESS_IND_MISSING = "{path} 경로의 간접효과는 {what}의 값을 결과에서 구할 수 없어 통계적 유의성을 판단할 수 없었다."
PROCESS_TYPE = "{path} 경로의 매개 유형은 {type:으로} 나타났다."
PROCESS_TYPE_NONE = "{path} 경로에서는 매개효과가 나타나지 않았다."
PROCESS_TYPE_UNKNOWN = "{path} 경로의 매개 유형은 필요한 값이 없어 정하지 않았다."

INTERACTION_TERM = "{a} × {b}"
INTERACTION_BOTH = "{a:과} {b}의 두"
PROCESS_INT_SIG = "{term} 상호작용은 {y}에 대해 통계적으로 유의하였다({stats})."
PROCESS_INT_NS = "{term} 상호작용은 {y}에 대해 통계적으로 유의하지 않았다({stats})."
AT_VALUE = "{mod} = {value}"
AT_VALUE_CENTERED = "{mod}(평균중심화) = {value}"
AT_GROUP = "{mod:이} {group}"
PROCESS_COND_SIG = "{at}일 때 {x:이} {y}에 미치는 조건부 효과는 통계적으로 유의하였다({stats})."
PROCESS_COND_NS = "{at}일 때 {x:이} {y}에 미치는 조건부 효과는 통계적으로 유의하지 않았다({stats})."
PROCESS_JN_ONE_ABOVE = "Johnson-Neyman 기법으로 확인한 결과, {w:이} {v}보다 큰 구간(표본의 {pct}%)에서 {x}의 조건부 효과가 통계적으로 유의하였다."
PROCESS_JN_ONE_BELOW = "Johnson-Neyman 기법으로 확인한 결과, {w:이} {v}보다 작은 구간(표본의 {pct}%)에서 {x}의 조건부 효과가 통계적으로 유의하였다."
PROCESS_JN_TWO_OUTSIDE = (
    "Johnson-Neyman 기법으로 확인한 결과, {w:이} {v1}보다 작은 구간(표본의 {pct1}%)과 {v2}보다 큰 구간"
    "(표본의 {pct2}%)에서 {x}의 조건부 효과가 통계적으로 유의하였다."
)
PROCESS_JN_TWO_INSIDE = "Johnson-Neyman 기법으로 확인한 결과, {w:이} {v1}보다 크고 {v2}보다 작은 구간에서 {x}의 조건부 효과가 통계적으로 유의하였다."
PROCESS_JN_NONE = "Johnson-Neyman 기법으로 확인한 결과, 관측된 {w}의 범위 안에서 조건부 효과의 유의성이 바뀌는 지점은 없었다."
PROCESS_JN_UNCLEAR = "Johnson-Neyman 지점({points})의 어느 쪽에서 조건부 효과가 유의한지는 결과 표로 판단할 수 없었다."
PROCESS_COND_DIRECT_SIG = "{at}일 때 {x:이} {y}에 미치는 조건부 직접효과는 통계적으로 유의하였다({stats})."
PROCESS_COND_DIRECT_NS = "{at}일 때 {x:이} {y}에 미치는 조건부 직접효과는 통계적으로 유의하지 않았다({stats})."
PROCESS_COND_IND_SIG = (
    "{at}일 때 {path} 경로의 조건부 간접효과는 {effect}이며, {conf}% 부트스트랩 신뢰구간 {ci}에 "
    "{zero:이} 포함되지 않아 통계적으로 유의하였다."
)
PROCESS_COND_IND_NS = (
    "{at}일 때 {path} 경로의 조건부 간접효과는 {effect}이며, {conf}% 부트스트랩 신뢰구간 {ci}에 "
    "{zero:이} 포함되어 통계적으로 유의하지 않았다."
)
PROCESS_INDEX_SIG = (
    "{path} 경로의 조절된 매개지수는 {index}이며, {conf}% 부트스트랩 신뢰구간 {ci}에 {zero:이} 포함되지 않아 "
    "조절된 매개효과가 통계적으로 유의하였다."
)
PROCESS_INDEX_NS = (
    "{path} 경로의 조절된 매개지수는 {index}이며, {conf}% 부트스트랩 신뢰구간 {ci}에 {zero:이} 포함되어 "
    "조절된 매개효과는 통계적으로 유의하지 않았다."
)
PROCESS_INDEX_GROUP_SIG = (
    "{path} 경로에서 {at}인 집단과 기준 집단의 조건부 간접효과 차이(조절된 매개지수)는 {index}이며, "
    "{conf}% 부트스트랩 신뢰구간 {ci}에 {zero:이} 포함되지 않아 통계적으로 유의하였다."
)
PROCESS_INDEX_GROUP_NS = (
    "{path} 경로에서 {at}인 집단과 기준 집단의 조건부 간접효과 차이(조절된 매개지수)는 {index}이며, "
    "{conf}% 부트스트랩 신뢰구간 {ci}에 {zero:이} 포함되어 통계적으로 유의하지 않았다."
)
PROCESS_INDEX_NONE = (
    "Model {model}에서 {path} 경로의 조절된 매개지수는 산출되지 않아 조절된 매개효과의 통계적 유의성을 "
    "판단할 수 없었다. 위에 제시한 조건부 간접효과를 바탕으로 연구자가 직접 판정한다(사용자 판정)."
)
PROCESS_INDEX_MISSING = "{path} 경로의 조절된 매개지수는 부트스트랩 신뢰구간을 결과에서 구할 수 없어 통계적 유의성을 판단할 수 없었다."

# ---------------------------------------------------------------------------
# T-38: 빈도 (조사대상자의 일반적 특성), 탐색 (정규성), Harman 단일요인
# ---------------------------------------------------------------------------

FREQ_INTRO = "조사대상자의 일반적 특성을 살펴보기 위해 빈도분석을 실시하였다."
FREQ_CATEGORY = "{label} {n}명({pct}%)"
FREQ_VAR = "{var:은} {list:으로} 나타났다."

EXAMINE_INTRO = "{var}의 정규성을 확인하기 위해 Kolmogorov-Smirnov 검정(Lilliefors 보정)과 Shapiro-Wilk 검정을 실시하였다."
EXAMINE_SHAPE = "{var}의 왜도는 {skew}, 첨도는 {kurt:이었}다."
EXAMINE_TEST_SIG = "{test} 검정 결과는 통계적으로 유의하여({stats}) 정규분포를 따른다고 보기 어렵다."
EXAMINE_TEST_NS = "{test} 검정 결과는 통계적으로 유의하지 않아({stats}) 정규분포를 따른다는 가정을 기각하지 않았다."
EXAMINE_KS_LOWER = "Kolmogorov-Smirnov 검정의 유의확률은 Lilliefors 표의 하한값이다."
EXAMINE_SHAPE_OK = "왜도 절댓값 {skew_lim}, 첨도 절댓값 {kurt_lim}의 기준을 넘지 않았다."
EXAMINE_SHAPE_VIOLATE = "왜도 절댓값 {skew_lim} 또는 첨도 절댓값 {kurt_lim}의 기준을 넘었다."

HARMAN_EIGEN = "회전하지 않은 첫 번째 요인의 고유값은 {eig:이었}고, 고유값이 {one} 이상인 요인은 {k}개였다."
