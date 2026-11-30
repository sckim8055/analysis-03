"""전체 보고서 모형 (T-40; 계산 없음). interpret.report 가 만들고 exporting.report 가 Word·Excel 로 쓴다.

순서 (계획서 7장·4.8): 표본 특성 → 측정도구 타당도·신뢰도 → 기술통계·상관 → 가설 검증 → 가설 검증 결과 요약표.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from reporting.table import Table

SECTIONS = (
    ("sample", "표본 특성"),
    ("measurement", "측정도구의 타당도와 신뢰도"),
    ("descriptives", "기술통계와 상관관계"),
    ("hypotheses", "가설 검증"),
    ("summary", "가설 검증 결과 요약"),
)
SECTION_KEYS = tuple(k for k, _t in SECTIONS)


@dataclass(frozen=True)
class ReportParagraph:
    """본문 문단: 서식 없는 문자열과 기울임 범위 [(시작, 끝)] (끝 제외)."""

    text: str
    italic: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True)
class ReportItem:
    """표 하나 (캡션 번호는 쓰는 쪽이 순서대로) + 표 뒤 문단. analysis_id·run_id 는 출처 기록용."""

    table: Table
    paragraphs: tuple[ReportParagraph, ...] = ()
    analysis_id: str | None = None
    run_id: str | None = None


@dataclass(frozen=True)
class ReportSection:
    key: str
    title: str
    items: tuple[ReportItem, ...] = ()


@dataclass(frozen=True)
class Report:
    title: str
    notice: tuple[str, ...] = ()  # 첫 쪽 안내: 빠진·낡은 실행 (조용히 빼지 않음)
    sections: tuple[ReportSection, ...] = ()
    missing: tuple[dict, ...] = field(default=())  # [{"analysis_id", "reason"}] (기계용)


__all__ = ["SECTIONS", "SECTION_KEYS", "Report", "ReportItem", "ReportParagraph", "ReportSection"]
