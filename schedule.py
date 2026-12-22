"""Shared schedule file and teaching week rules. No optional export libraries needed."""

from __future__ import annotations

import re
from pathlib import Path

from courses import ROOT

DEFAULT_RESULTS_DIR = ROOT / "selected_results"


def latest_input_file() -> Path:
    candidates = DEFAULT_RESULTS_DIR.glob("selected_courses_*.json")
    latest = max(candidates, key=lambda path: path.stat().st_mtime_ns, default=None)
    if latest is None:
        raise FileNotFoundError("未找到已选课表，请先运行 query_selected.py 或在桌面端刷新已选。")
    return latest


def week_name_matches(week_name: str, week: int) -> bool:
    """当导出数据缺少 week 位串时，尽量从 weekName 判断周次。"""

    text = week_name.replace(" ", "")
    if not text:
        return True

    # API 正常会提供 week 位串；这里只作为兼容旧导出文件的兜底规则。
    if "单双周" in text:
        text = text.replace("单双周", "")
    if "单周" in text and week % 2 == 0:
        return False
    if "双周" in text and week % 2 == 1:
        return False

    matches = list(re.finditer(r"(\d+)(?:[-~至—](\d+))?", text))
    for match in matches:
        start, end = match.groups()
        if int(start) <= week <= int(end or start):
            return True
    return not matches


def week_active(mask: str, week_name: str, week: int) -> bool:
    if week <= 0:
        return False
    if mask and set(mask) <= {"0", "1"}:
        return week <= len(mask) and mask[week - 1] == "1"
    return week_name_matches(week_name, week)
