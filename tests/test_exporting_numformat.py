"""T-18 Excel 숫자 서식과 작은 표시기 (exporting.numformat)."""

from __future__ import annotations

import pytest
from exporting.numformat import PLAIN_NUMBER, excel_display, number_format


def test_number_format_strings():
    assert number_format(0, False) == "0"
    assert number_format(0, True) == "0"
    assert number_format(3, False) == "0.000"
    assert number_format(2, False) == "0.00"
    assert number_format(3, True) == ".000;-.000"
    assert number_format(1, True) == ".0;-.0"
    for bad in (-1, 1.5, True, None):
        with pytest.raises(ValueError):
            number_format(bad, False)


@pytest.mark.parametrize(
    ("value", "fmt", "text"),
    [
        (20.5612, "0.000", "20.561"),
        (-1.23449, "0.000", "-1.234"),
        (-0.0624390614741441, "0.000", "-0.062"),
        (-0.0624390614741441, ".000;-.000", "-.062"),
        (0.953, ".000;-.000", ".953"),
        (0.0, ".000;-.000", ".000"),
        (6.061071589561951e-09, ".000;-.000", ".000"),
        (0.0005, ".000;-.000", ".001"),  # 동점은 0 에서 먼 쪽
        (0.99996, ".000;-.000", "1.000"),  # 반올림해 1 이 되면 정수부가 보임
        (1.0, ".000;-.000", "1.000"),
        (-3.5, ".0;-.0", "-3.5"),
        (320, "0", "320"),
        (319.99999999999, "0", "320"),
        (2.5, "0", "3"),
        (12.153125, "0.0000", "12.1531"),
        (1e20, "0.00", "100000000000000000000.00"),
        # 2.675 의 2진 값은 2.67499999999999982236431605997495353221893310546875 이지만
        # Excel 은 15 자리 십진수 2.675 로 보고 반올림한다 → 2.68 (reporting 은 2.67).
        (2.675, "0.00", "2.68"),
        # 반올림해 0 이 되는 음수: Excel 은 음수 구역을 쓴다 (reporting 은 -0 을 쓰지 않음)
        (-0.0001, ".000;-.000", "-.000"),
        (-0.0001, "0.000", "-0.000"),
    ],
)
def test_excel_display(value, fmt, text):
    assert excel_display(value, fmt) == text


def test_excel_display_rejects_other_formats():
    for fmt in ("General", "#,##0.00", "0.00%", "0;0;0", "-0.00", "0.000;0.000"):
        with pytest.raises(ValueError):
            excel_display(1.0, fmt)
    with pytest.raises(TypeError):
        excel_display(True, "0")


def test_plain_number_pattern():
    for text in ("20.561", "-.062", ".953", "320", "1.000", "-0.062", "0"):
        assert PLAIN_NUMBER.fullmatch(text)
    for text in ("20.561***", "<.001", "", "-", "1.", "+1.0", "1e5", "p < .001", "-3.210*"):
        assert not PLAIN_NUMBER.fullmatch(text)
