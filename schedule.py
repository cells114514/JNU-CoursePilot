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

# Some search endpoints put the entire timetable in teachingPlace.
_PLACE_TIME = re.compile(
    r"([第\d][\d,，、周单双()（）~至—\- ]*周(?:[（(][单双]周?[）)])?)\s*"
    r"(?:星期|周)([一二三四五六日天1-7])\s*第?(\d+)节?"
    r"(?:\s*[-~至—]\s*第?(\d+))?节"
)


def target_slots(course):
    slots = course.get("teachingTimeList") or []
    if not slots:
        place = str(course.get("teachingPlace") or "")
        matches = list(_PLACE_TIME.finditer(place))
        for i, match in enumerate(matches):
            weeks, day, start, end = match.groups()
            limit = matches[i + 1].start() if i + 1 < len(matches) else len(place)
            slots.append(dict(
                weekName=weeks.replace("(单)", "单周").replace("(双)", "双周")
                               .replace("（单）", "单周").replace("（双）", "双周"),
                dayOfWeek=int(day) if day.isdigit() else "一二三四五六日".index(day.replace("天", "日")) + 1,
                beginSection=start, endSection=end or start,
                teachingPlace=place[match.end():limit].strip(" \n\r;；,，"),
            ))
    for slot in slots:
        yield {**course, **slot, "teachingClassID": course["teachingClassID"], "_pending": True}


def meeting_time(row):
    try:
        day = int(row["dayOfWeek"])
        start = int(row["beginSection"])
        end = int(row.get("endSection") or start)
    except (KeyError, TypeError, ValueError):
        return None
    if 1 <= day <= 7 and 1 <= start <= end <= 48:
        return day, start, end


def meeting_weeks(row):
    mask = str(row.get("week") or "")
    name = str(row.get("weekName") or "")
    return {w for w in range(1, 53) if week_active(mask, name, w)}


def plan_schedule(selected, targets):
    """Return preview rows and per-target warnings without modifying saved selections."""
    rows = list(selected)
    chosen = {str(r.get("teachingClassID")) for r in selected}
    for cid, course in targets.items():
        if cid not in chosen:
            rows.extend(slot for slot in target_slots(course) if meeting_time(slot))

    warnings = {}
    meetings = []
    for row in rows:
        time = meeting_time(row)
        if time:
            meetings.append((row, time, meeting_weeks(row)))
    for row, (day, start, end), weeks in meetings:
        if not row.get("_pending"):
            continue
        cid = row["teachingClassID"]
        for other, (d, a, b), active in meetings:
            if day != d or max(start, a) > min(end, b) or not weeks.intersection(active):
                continue
            if str(other.get("teachingClassID")) == cid:
                continue
            kind = "目标" if other.get("_pending") else "已选"
            name = other.get("courseName") or "未命名课程"
            common = "、".join(map(str, sorted(weeks & active)))
            detail = (f"与{kind}《{name}》({other.get('teachingClassID')}) 冲突"
                      f"\n第 {common} 周，周{'一二三四五六日'[day-1]} 第 {max(start,a)}–{min(end,b)} 节")
            warnings.setdefault(cid, set()).add(detail)
    return rows, warnings
