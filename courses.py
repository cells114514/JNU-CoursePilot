"""Course and round rules used by both interfaces, independent of HTTP and Qt."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
CHINA = timezone(timedelta(hours=8))
# Course type -> title, availability field, default query endpoint
SOURCES = {
    "QXKC": ("全校课程", "displayALLKC", "publicCourse"),
    "TJKC": ("推荐班课程", "displayTJKC", "recommendedCourse"),
    "FANKC": ("方案内课程", "displayFANKC", "programCourse"),
    "CXKC": ("本学期待重修课程", "displayCXKC", "programCourse"),
}
DICTIONARIES = {
    "KKDW": "KKDWDM",
    "XGXKLB": "XGXKLBDM",
    "KCXF": "KCXF",
    "XQ": "campus",
    "KCXZ": "KCXZ",
    "KCLB": "KCLB",
}
FILTERS = {
    "KKDWDM": "排课单位",
    "XGXKLBDM": "校公选课类别",
    "KCXF": "学分",
    "campus": "校区",
    "SFMOOC": "是否慕课",
    "SKXQ": "星期",
    "KSJC": "开始节次",
    "JSJC": "结束节次",
    "KCLB": "课程类别",
    "KCXZ": "课程性质",
    "checkConflict": "是否冲突",
    "checkCapacity": "是否已满",
    "CXCKLX": "重修类型",
}
SCHOOL_FILTERS = ("KKDWDM", "XGXKLBDM", "KCXF", "campus", "SFMOOC", "SKXQ", "KSJC", "JSJC")
PROGRAM_FILTERS = ("KCLB", "KCXZ", "checkConflict", "checkCapacity", "campus")
FORM_FIELDS = ("campus", "checkConflict", "checkCapacity")
LOST_VIEWS = {"all": "全部", "unread": "未读", "read": "已读"}


class ServiceError(Exception):
    """A message suitable for either interface."""


def source_filters(source):
    if source not in SOURCES:
        return ()
    if source == "QXKC":
        return SCHOOL_FILTERS
    return PROGRAM_FILTERS + (("CXCKLX",) if source == "CXKC" else ())


def batch_list(profile):
    values = profile.get("electiveBatchList") if isinstance(profile, dict) else None
    return [b for b in values if isinstance(b, dict) and b.get("code")] if isinstance(values, list) else []


def batch_by_code(profile, code):
    batches = batch_list(profile)
    if not code and len(batches) == 1:
        return batches[0]
    for batch in batches:
        if code == batch["code"]:
            return batch
    raise ServiceError("请选择当前学生资料中的有效批次码，可运行 python query_course.py --batches 查看。")


def available_sources(batch):
    return [key for key, (_, flag, _) in SOURCES.items() if str(batch.get(flag, "1")) == "1"]


def window_state(batch, now=None):
    def parse(value):
        dt = datetime.fromisoformat(str(value).replace("/", "-").replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=CHINA)

    try:
        start, end = parse(batch.get("beginTime")), parse(batch.get("endTime"))
    except (TypeError, ValueError):
        return "unknown"
    if start >= end:
        return "unknown"
    now = now or datetime.now(CHINA)
    if now.tzinfo is None:
        now = now.replace(tzinfo=CHINA)
    return "future" if now < start else "expired" if now >= end else "open"


def batch_summary(batch):
    state = {"future": "未开始", "expired": "已结束", "open": "开放时段", "unknown": "时间未知"}[
        window_state(batch)
    ]
    return " · ".join(
        str(v)
        for v in (
            batch.get("schoolTermName") or batch.get("schoolTerm"),
            batch.get("weekRange"),
            batch.get("typeName"),
            state,
        )
        if v
    )


def normalize_dictionary(data):
    result = {}
    for remote, field in DICTIONARIES.items():
        entries = data.get(remote)
        if isinstance(entries, list):
            result[field] = {
                str(e["name"]): str(e["code"])
                for e in entries
                if isinstance(e, dict) and e.get("name") and e.get("code") not in (None, "")
            }
    return result


def section_count(batch):
    count = 0
    for period in ("morning", "afternoon", "night"):
        value = batch.get(period + "SectionNumber")
        count += int(value) if str(value).isdigit() else len(batch.get(period + "SectionList") or [])
    return count if 0 < count <= 48 else 13


def filter_options(local, online, batch):
    local = local if isinstance(local, dict) else {}
    online = online if isinstance(online, dict) else {}
    options = {}
    for key in FILTERS:
        mapping = local.get(key, {})
        values = (
            {str(k): str(v) for k, v in mapping.items() if not k.startswith("_")}
            if isinstance(mapping, dict)
            else {}
        )
        if isinstance(online.get(key), dict):
            values.update(online[key])
        options[key] = values
    options["SKXQ"] = {"星期" + day: str(i) for i, day in enumerate("一二三四五六日", 1)}
    for key in ("KSJC", "JSJC"):
        options[key] = {f"第 {i} 节": str(i) for i in range(1, section_count(batch) + 1)}
    for key in ("SFMOOC", "checkCapacity", "checkConflict"):
        options[key] = {"是": "1", "否": "0"}
    options["CXCKLX"] = {"缓考首修": "1", "重修": "2"}
    return options


def search_filters(config):
    values = dict(config.get("filters") or {})
    for key in FORM_FIELDS:
        if key in config:
            values[key] = config[key]
    return {k: str(v).strip() for k, v in values.items() if v is not None and str(v).strip()}


def search_config(defaults, *, batch, source, keyword, page, size, filters):
    """Both interfaces keep the existing query_config.json format."""
    config = dict(
        defaults,
        electiveBatchCode=batch,
        teachingClassType=source,
        searchName=str(keyword or "").strip(),
        pageNumber=str(page),
        pageSize=str(size),
    )
    fields = {key: filters[key] for key in source_filters(source) if key in filters}
    for key in FORM_FIELDS:
        config[key] = fields.pop(key, "")
    config["filters"] = fields
    return config


def query_payload(config, profile, options, public=True):
    """Return endpoint and form. Search page indices are zero based at the API."""
    batch = batch_by_code(profile, config.get("electiveBatchCode"))
    source = config.get("teachingClassType") or "QXKC"
    if source not in available_sources(batch):
        raise ServiceError("本轮次没有开放该课程入口，请重新选择。")
    endpoint = SOURCES[source][2]
    if source == "QXKC" and not public:
        endpoint = "queryCourse"
    try:
        page, size = int(config.get("pageNumber", 0)), int(config.get("pageSize", 10))
    except (ValueError, TypeError) as error:
        raise ServiceError("页码和每页数量应为整数。") from error
    if page < 0 or size < 1:
        raise ServiceError("页码不能小于 0，每页至少查询一条。")
    raw = config.get("filters") or {}
    if not isinstance(raw, dict):
        raise ServiceError("filters 应为筛选项与取值的映射。")
    values = search_filters(config)
    fields = {}
    for key in source_filters(source):
        value = values.get(key)
        if not value:
            continue
        code = str(options.get(key, {}).get(value, value))
        if any(ch in code for ch in ",:\r\n"):
            raise ServiceError(f"{FILTERS[key]}的代码含无效分隔符。")
        if (
            key in ("SKXQ", "KSJC", "JSJC", "SFMOOC", "checkConflict", "checkCapacity", "CXCKLX")
            and code not in options[key].values()
        ):
            raise ServiceError(f"请核对{FILTERS[key]}的取值。")
        fields[key] = code
    if "KSJC" in fields and "JSJC" in fields and int(fields["KSJC"]) > int(fields["JSJC"]):
        raise ServiceError("开始节次不能晚于结束节次。")
    campus = fields.pop("campus", "")
    if not campus and source != "QXKC":
        campus = str(profile.get("campus") or "")
    data = {
        "studentCode": str(profile["code"]),
        "campus": campus,
        "electiveBatchCode": batch["code"],
        "isMajor": str(config.get("isMajor", "1")),
        "teachingClassType": source,
    }
    if source != "QXKC":
        for key in ("checkConflict", "checkCapacity"):
            data[key] = fields.pop(key, "")
    order = ("KCXF", "JSJC", "KSJC", "SKXQ", "SFMOOC", "KKDWDM", "XGXKLBDM", "CXCKLX", "KCLB", "KCXZ")
    data["queryContent"] = (
        "".join(f"{k}:{fields[k]}," for k in order if k in fields) + str(config.get("searchName") or "").strip()
    )
    setting = {"data": data, "pageSize": str(size), "pageNumber": str(page), "order": config.get("order") or ""}
    return endpoint, {"querySetting": json.dumps(setting, ensure_ascii=False)}


def flatten_courses(rows, batch_code):
    """Public courses are flat. Program, retake and recommended courses group classes in tcList."""
    out = []
    for course in rows:
        parent = {k: v for k, v in course.items() if k != "tcList"}
        children = course.get("tcList") or [parent]
        for child in children:
            if not isinstance(child, dict):
                raise ServiceError("教学班数据格式异常。")
            row = {**parent, **{k: v for k, v in child.items() if v is not None}}
            row["courseTypeName"] = row.get("courseTypeName") or row.get("typeName")
            row["teachingClassID"] = str(row.get("teachingClassID") or row.get("teachingClassId") or "")
            row["electiveBatchCode"] = row.get("electiveBatchCode") or batch_code
            times = row.get("teachingTimeList")
            row["teachingTimeList"] = [t for t in times if isinstance(t, dict)] if isinstance(times, list) else []
            out.append(row)
    return out


def capacity(row):
    selected, limit = row.get("numberOfSelected"), row.get("classCapacity")
    try:
        left = str(max(0, int(limit) - int(selected)))
    except (TypeError, ValueError):
        left = "—"
    return f"{selected if selected is not None else '—'} / {limit if limit is not None else '—'}", left


def course_status(row):
    if not row.get("teachingClassID"):
        return "暂无教学班"
    for key, flag, description in (
        ("isChoose", "1", "已选"),
        ("hasTest", "1", "需选实验班"),
        ("isConflict", "1", "时间冲突"),
        ("isFull", "1", "已满"),
        ("canSelect", "0", "不可选"),
        ("canSelect", "1", "可选"),
    ):
        if str(row.get(key)) == flag:
            return description
    return "待检查"


def time_text(slot):
    day = str(slot.get("dayOfWeek") or "?")
    day = slot.get("dayOfWeekName") or (
        "周" + ("一二三四五六日"[int(day) - 1] if day in tuple("1234567") else day)
    )
    time = f"{slot['startTime']}-{slot['endTime']}" if slot.get("startTime") and slot.get("endTime") else ""
    return "  ".join(
        str(v)
        for v in (
            slot.get("weekName"),
            day,
            f"第{slot.get('beginSection') or '?'}-{slot.get('endSection') or '?'}节",
            time,
            slot.get("teachingPlace"),
        )
        if v
    )


def course_text(row):
    count, left = capacity(row)
    values = [
        ("课程", row.get("courseName")),
        ("课程号", row.get("courseNumber")),
        ("教学班 ID", row.get("teachingClassID")),
        ("批次码", row.get("electiveBatchCode")),
        ("教师", row.get("teacherName")),
        ("校区", row.get("campusName")),
        ("学分", row.get("credit")),
        ("学时", row.get("hours")),
        ("开课单位", row.get("departmentName")),
        ("课组", row.get("courseGroupName")),
        ("课程性质", row.get("courseNatureName")),
        ("课程类别", row.get("courseTypeName")),
        ("主辅修", row.get("majorFlag")),
        ("校公选课类别", row.get("publicCourseTypeName")),
        ("慕课", {"1": "是", "0": "否"}.get(str(row.get("isMooc")))),
        ("授课语言", row.get("teachLanguageName")),
        ("已选 / 容量", count),
        ("剩余名额", left),
        ("状态", course_status(row)),
        (
            "上课安排",
            "\n".join(time_text(s) for s in row.get("teachingTimeList") or [] if isinstance(s, dict))
            or row.get("teachingPlace"),
        ),
        ("考试时间", row.get("examTime")),
        ("考试类型", row.get("examTypeName")),
        ("冲突说明", row.get("conflictDesc")),
        ("备注", row.get("extInfo")),
    ]
    return "\n".join(f"{name}    {value if value not in (None, '') else '—'}" for name, value in values)


def schedule_text(rows):
    return (
        "\n".join(
            f"{r.get('courseName')} [{r.get('teachingClassID')}] {r.get('teacherName') or ''}  {time_text(r)}"
            for r in rows
        )
        or "无已选排课记录"
    )


def unique_slots(rows):
    """A single timetable can be returned by several rounds. Preserve distinct meetings."""
    seen = set()
    result = []
    for row in rows:
        key = tuple(str(row.get(k) or "").strip() for k in (
            "schoolTerm", "teachingClassID", "courseNumber", "courseName", "courseIndex",
            "dayOfWeek", "beginSection", "endSection", "week", "weekName", "teacherName",
            "teachingPlace", "startTime", "endTime", "expGroupCode",
        ))
        if key not in seen:
            seen.add(key)
            result.append(row)
    return result


def selected_count(rows):
    return len(
        {
            str(row["teachingClassID"])
            for row in rows
            if row.get("teachingClassID") and str(row.get("isTest")) != "1"
        }
    )


def credit_line(title, limit, selected):
    def number(value):
        try:
            parsed = Decimal(str(value))
            return parsed if parsed.is_finite() else None
        except InvalidOperation:
            return None

    cap = number(str(limit).split(",")[-1])
    used = number(selected)
    if cap is None or cap <= 0:
        cap = None
    left = cap - used if cap is not None and used is not None else None
    return (
        title
        + "    "
        + "   ".join(
            f"{k} {v if v is not None else '—'}" for k, v in (("已选", used), ("上限", cap), ("剩余", left))
        )
    )


def format_profile(profile: dict[str, Any], batch, credits=None, online=None):
    data = profile if credits is None else credits
    lines = [
        " · ".join(
            str(profile[k])
            for k in ("name", "code", "collegeName", "majorName", "schoolClassName", "campusName")
            if profile.get(k)
        ),
        batch_summary(batch),
        str(batch.get("name") or "未命名轮次") + "  " + str(batch.get("code") or ""),
        credit_line("主修", profile.get("limitElective"), data.get("needCreditZx")),
        credit_line("辅修", profile.get("limitElectiveFx"), data.get("needCreditFx")),
    ]
    if online is not None:
        lines.append(f"当前选课在线人数 {online}")
    return "\n".join(filter(None, lines))
