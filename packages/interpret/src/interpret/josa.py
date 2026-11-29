"""한국어 조사 고르기 (은/는, 이/가, 을/를, 과/와, 으로/로, 이었/였, 이며/며).

앞말의 마지막 소리(받침 유무, ㄹ 받침)로 고른다.
- 한글 음절: 받침으로 판단.
- 숫자: 마지막 숫자를 읽는 소리 (0 영·십·백·천·만, 1 일, 2 이, 3 삼, 4 사, 5 오, 6 육, 7 칠, 8 팔, 9 구).
- 끝의 괄호 묶음 ``(…)`` 과 ``[…]`` 은 건너뛴다 (한국어 논문 관례: 조사는 괄호 앞말에 붙는다).
- ``%`` 는 '퍼센트'(받침 없음), ``²`` 는 '제곱'(받침 ㅂ).
- 로마자·그리스 문자는 글자 이름으로 어림한다 (L, M, N, R 은 받침; L, R 은 ㄹ).
판단할 수 없으면 ``은(는)`` 처럼 두 형태를 함께 쓴다.
"""

from __future__ import annotations

NONE, RIEUL, OTHER = "none", "rieul", "other"

# 조사 이름 → (받침 있을 때, 받침 없을 때)
PAIRS = {
    "은": ("은", "는"),
    "이": ("이", "가"),
    "을": ("을", "를"),
    "과": ("과", "와"),
    "으로": ("으로", "로"),
    "이었": ("이었", "였"),
    "이며": ("이며", "며"),
}

_DIGIT = {
    "0": OTHER, "1": RIEUL, "2": NONE, "3": OTHER, "4": NONE,
    "5": NONE, "6": OTHER, "7": RIEUL, "8": RIEUL, "9": NONE,
}
_LETTER_UPPER = {"L": RIEUL, "R": RIEUL, "M": OTHER, "N": OTHER}
_LETTER_LOWER_OTHER = set("bcdgkmnpt")
_LETTER_LOWER_RIEUL = set("lr")
_GREEK = {"α": NONE, "β": NONE, "χ": NONE, "Δ": NONE, "φ": NONE}
_CLOSE = {")": "(", "]": "["}


def _strip(text: str) -> str:
    """끝의 공백과 괄호 묶음을 걷어 낸다."""
    text = text.rstrip()
    while text and text[-1] in _CLOSE:
        close, open_ = text[-1], _CLOSE[text[-1]]
        depth = 0
        for i in range(len(text) - 1, -1, -1):
            if text[i] == close:
                depth += 1
            elif text[i] == open_:
                depth -= 1
                if depth == 0:
                    text = text[:i].rstrip()
                    break
        else:
            return text  # 짝이 맞지 않으면 그대로
    return text


def final_sound(text: str) -> str | None:
    """앞말의 마지막 소리: ``none`` (받침 없음), ``rieul`` (ㄹ 받침), ``other`` (그 밖의 받침), 모르면 None."""
    text = _strip(text)
    if not text:
        return None
    ch = text[-1]
    if "가" <= ch <= "힣":
        jong = (ord(ch) - 0xAC00) % 28
        if jong == 0:
            return NONE
        return RIEUL if jong == 8 else OTHER
    if ch in _DIGIT:
        return _DIGIT[ch]
    if ch == "%":
        return NONE
    if ch == "²":
        return OTHER
    if ch in _GREEK:
        return _GREEK[ch]
    if "A" <= ch <= "Z":
        return _LETTER_UPPER.get(ch, NONE)
    if "a" <= ch <= "z":
        if ch in _LETTER_LOWER_RIEUL:
            return RIEUL
        return OTHER if ch in _LETTER_LOWER_OTHER else NONE
    return None


def josa(text: str, name: str) -> str:
    """text 뒤에 붙일 조사. name 은 PAIRS 의 키 (예: ``"은"``)."""
    if name not in PAIRS:
        raise ValueError(f"알 수 없는 조사: {name!r}")
    with_final, without = PAIRS[name]
    sound = final_sound(text)
    if sound is None:
        return f"{with_final}({without})"
    if name == "으로":
        return without if sound in (NONE, RIEUL) else with_final
    return without if sound == NONE else with_final
