"""dataprep: 자료 입력, 스냅숏, 변경 기록, 분석 표본 (데이터베이스 없음).

흐름: 리더(read_csv / read_xlsx / read_sav / read_google_sheet) → (RawUpload, Dataset)
→ ChangeLog 에 작업 기록 → apply(원자료, 기록) = Snapshot (snapshot_hash)
→ detect_issues / small_groups 로 점검 → AnalysisSample.confirm(snapshot) → statcore.
"""

from dataprep.changelog import ChangeLog, Snapshot, apply
from dataprep.detect import detect_issues, small_groups
from dataprep.errors import DataprepError
from dataprep.export import step_export
from dataprep.gsheet import fetch_google_sheet, google_sheet_csv_url, google_sheet_file_name, read_google_sheet
from dataprep.model import ColumnMeta, Dataset, RawUpload
from dataprep.profile import category_frequencies, column_profile, suggest_codes
from dataprep.readers import (
    read_csv,
    read_csv_bytes,
    read_sav,
    read_sav_bytes,
    read_xlsx,
    read_xlsx_bytes,
)
from dataprep.roles import suggest_roles
from dataprep.sample import AnalysisSample, ItemMatrix, SampleRefusal

__version__ = "0.1.0"

__all__ = [
    "AnalysisSample",
    "ChangeLog",
    "ColumnMeta",
    "DataprepError",
    "Dataset",
    "ItemMatrix",
    "RawUpload",
    "SampleRefusal",
    "Snapshot",
    "apply",
    "category_frequencies",
    "column_profile",
    "detect_issues",
    "fetch_google_sheet",
    "google_sheet_csv_url",
    "google_sheet_file_name",
    "read_csv",
    "read_csv_bytes",
    "read_google_sheet",
    "read_sav",
    "read_sav_bytes",
    "read_xlsx",
    "read_xlsx_bytes",
    "small_groups",
    "step_export",
    "suggest_codes",
    "suggest_roles",
]
