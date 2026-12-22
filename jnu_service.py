"""Shared synchronous JNU operations. No dependency on Qt or CLI entry points."""

from __future__ import annotations

import json
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

from courses import (
    LOST_VIEWS,
    ROOT,
    ServiceError,
    available_sources,
    batch_by_code,
    batch_list,
    course_text,
    filter_options,
    flatten_courses,
    format_profile,
    normalize_dictionary,
    query_payload,
    schedule_text,
    search_config,
    selected_count,
    unique_slots,
)

SITE = "https://jwxk.jnu.edu.cn"
API = f"{SITE}/xsxkapp/sys/xsxkapp"
INDEX_URL = f"{API}/*default/index.do"
ELECTIVE = f"{API}/elective"


class SessionExpired(ServiceError):
    pass


@dataclass(frozen=True)
class Credentials:
    student_code: str
    token: str
    cookies: dict[str, str]


def read_json(path: Path, fallback: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return fallback


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{time.time_ns()}.tmp")
    try:
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def read_config(filename: str) -> dict:
    path = ROOT / filename
    if not path.exists():
        return {}
    data = read_json(path)
    if not isinstance(data, dict):
        raise ServiceError(f"请检查 {filename}，文件必须是有效的 JSON 对象。")
    return data


def query_defaults() -> dict:
    config = read_config("query_config.json")
    if not isinstance(config.get("filters", {}), dict):
        raise ServiceError("query_config.json 中的 filters 必须是 JSON 对象。")
    return config


def load_credentials() -> Credentials:
    profile = read_json(ROOT / "student_info.json", {})
    token_file = read_json(ROOT / "token.json", {})
    cookies = read_json(ROOT / "cookies.json", {})
    student_code = str(profile.get("code") or "") if isinstance(profile, dict) else ""
    token = str(token_file.get("token") or "") if isinstance(token_file, dict) else ""
    if not re.fullmatch(r"[0-9]{10}", student_code) or not token or not isinstance(cookies, dict) or not cookies:
        raise ServiceError("缺少登录资料。请先运行 get_cookies.py 或在准备页登录。")
    return Credentials(student_code, token, {str(k): str(v) for k, v in cookies.items() if k})


def make_session(token: str, cookies: dict[str, str]) -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "X-Requested-With": "XMLHttpRequest",
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "Origin": SITE,
            "Referer": f"{API}/*default/grablessons.do?token={token}",
            "token": token,
            "language": "zh_cn",
        }
    )
    session.cookies.update({**{k: v for k, v in cookies.items() if k}, "token": token})
    return session


def _request_json(session: requests.Session, method: str, url: str, **kwargs: Any) -> dict[str, Any]:
    try:
        response = session.request(
            method, url, allow_redirects=False, timeout=kwargs.pop("timeout", 15), **kwargs
        )
    except requests.Timeout as error:
        raise ServiceError("请求超时，请稍后重试。") from error
    except requests.RequestException as error:
        raise ServiceError("网络请求失败，请检查连接后重试。") from error
    if response.status_code in {301, 302, 303, 307, 308, 401}:
        raise SessionExpired("会话已跳转到登录页，请重新登录。")
    if response.status_code != 200:
        raise ServiceError(f"教务系统返回 HTTP {response.status_code}。")
    try:
        payload = response.json()
    except ValueError as error:
        raise ServiceError("教务系统返回了非 JSON 内容。") from error
    if not isinstance(payload, dict):
        raise ServiceError("教务系统返回格式异常。")
    message = str(payload.get("msg") or "")
    if (
        str(payload.get("keyExpired")).lower() in {"true", "1"}
        or str(payload.get("code")) == "302"
        or any(term in message for term in ("未查询到登录信息", "身份不一致", "未登录", "请重新登录"))
    ):
        raise SessionExpired("登录状态已失效，请重新登录。")
    return payload


def fetch_profile(session: requests.Session, student_code: str) -> dict[str, Any]:
    payload = _request_json(
        session, "GET", f"{API}/student/{student_code}.do", params={"timestamp": int(time.time() * 1000)}
    )
    if str(payload.get("code")) != "1" or not isinstance(payload.get("data"), dict):
        raise ServiceError(str(payload.get("msg") or "学生信息验证失败。"))
    info = payload["data"]
    if str(info.get("code") or "") != student_code:
        raise ServiceError("登录账号与输入的学号不一致。")
    return info


@contextmanager
def connected():
    """Use one verified account for the entire operation."""
    credentials = load_credentials()
    with make_session(credentials.token, credentials.cookies) as session:
        profile = fetch_profile(session, credentials.student_code)
        write_json(ROOT / "student_info.json", profile)
        yield session, profile


def validate_saved_session() -> dict[str, Any]:
    with connected() as (_, profile):
        return profile


def _rows(payload):
    if str(payload.get("code")) != "1":
        raise ServiceError(str(payload.get("msg") or "课程查询失败。"))
    rows = payload.get("dataList")
    if rows is None and str(payload.get("totalCount")) == "0":
        return []
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ServiceError("未收到有效课程列表，已保留本地数据。")
    return rows


def _data(payload):
    if str(payload.get("code")) != "1" or not isinstance(payload.get("data"), dict):
        raise ServiceError(str(payload.get("msg") or "教务系统没有返回所需数据。"))
    return payload["data"]


def _public(session, name):
    return _data(
        _request_json(
            session,
            "GET",
            f"{API}/publicinfo/{name}.do",
            params={"timestamp": int(time.time() * 1000), "language": "zh_cn"},
        )
    )


def load_options(batch):
    return filter_options(read_json(ROOT / "SXDM.json", {}), read_json(ROOT / "course_options.json", {}), batch)


def refresh_options():
    with connected() as (session, _):
        dictionary = _public(session, "dictionary").get("dictionaryList")
        values = normalize_dictionary(dictionary) if isinstance(dictionary, dict) else {}
        if not any(values.values()):
            raise ServiceError("未返回可用的筛选选项，继续使用本地字典。")
        write_json(ROOT / "course_options.json", values)
        return values


def switch_batch(code):
    """Switch the local round, then load its first page with the same verified session."""
    with connected() as (session, profile):
        batch = batch_by_code(profile, code)
        config = query_defaults()
        sources = available_sources(batch)
        if not sources:
            raise ServiceError("本轮次没有开放支持的课程入口。")
        source = config.get("teachingClassType")
        config = search_config(
            config,
            batch=batch["code"],
            source=source if source in sources else sources[0],
            keyword="",
            filters={},
            page=0,
            size=config.get("pageSize") or 10,
        )
        result = _query_courses(session, profile, config, remember=True)
        return batch, result


def query_courses(config, *, remember=False):
    with connected() as (session, profile):
        return _query_courses(session, profile, config, remember=remember)


def _query_courses(session, profile, config, *, remember):
    batch = batch_by_code(profile, config.get("electiveBatchCode"))
    config = dict(
        config, electiveBatchCode=batch["code"], teachingClassType=config.get("teachingClassType") or "QXKC"
    )
    public = True
    if config["teachingClassType"] == "QXKC":
        try:
            public = str(_public(session, "sysparam").get("canSelectALLKC", "1")) == "1"
        except SessionExpired:
            raise
        except ServiceError:
            pass  # Older installations use publicCourse and may omit sysparam.
    endpoint, form = query_payload(config, profile, load_options(batch), public)
    result = _request_json(session, "POST", f"{ELECTIVE}/{endpoint}.do", data=form)
    raw = _rows(result)
    rows = flatten_courses(raw, batch["code"])
    if any(row["electiveBatchCode"] != batch["code"] for row in rows):
        raise ServiceError("课程列表与所选轮次不一致，已保留上次查询结果。")
    result["dataList"] = raw
    try:
        total = int(result.get("totalCount") or len(raw))
    except (ValueError, TypeError) as error:
        raise ServiceError("教务系统返回的课程总数无效。") from error
    size = int(config.get("pageSize", 10))
    pages = (total + size - 1) // size
    result["_queryConfig"] = config
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    keyword = re.sub(r"[^\w-]", "_", str(config.get("searchName") or "query"))[:32]
    path = ROOT / "query_results" / f"course_query_{keyword}_{stamp}.json"
    write_json(path, result)
    summary = f"本页 {len(rows)} 条，服务端共 {total} 条，{pages} 页"
    path.with_suffix(".log").write_text(summary + "\n\n" + "\n\n".join(map(course_text, rows)), encoding="utf-8")
    if remember:
        write_json(ROOT / "query_config.json", config)
    return {
        "count": len(rows),
        "total": total,
        "pages": pages,
        "path": str(path),
        "rows": rows,
        "summary": summary,
    }


def check_course(class_id, batch_code, conflict=""):
    if not str(class_id).isdigit() or not batch_code:
        raise ServiceError("缺少教学班 ID 或批次码。")
    with connected() as (session, profile):
        batch_by_code(profile, batch_code)
        payload = _request_json(
            session,
            "GET",
            f"{API}/util/canchoose.do",
            params={
                "xh": profile["code"],
                "jxbid": class_id,
                "xklcdm": batch_code,
                "timestamp": int(time.time() * 1000),
            },
        )
    reasons = _data(payload).get("reasonList")
    if not isinstance(reasons, list):
        raise ServiceError(str(payload.get("msg") or "未返回有效的检查结果。"))
    lines = [str(item) for item in reasons if item]
    if conflict:
        lines.append(f"上次查询的冲突说明  {conflict}")
    return "\n".join(lines) or str(payload.get("msg") or "系统未列出限制，最终结果以提交后查询为准。")


def query_profile(batch_code=None):
    with connected() as (session, profile):
        batch = batch_by_code(profile, batch_code)
        warning = ""
        try:
            credits = _data(
                _request_json(
                    session,
                    "POST",
                    f"{API}/student/xkxf.do",
                    data={
                        "xh": profile["code"],
                        "xklcdm": batch["code"],
                        "xklclx": batch.get("batchType") or "",
                    },
                )
            )
        except SessionExpired:
            raise
        except ServiceError as error:
            credits = {}
            warning = f"\n学分查询未完成。{error}"
        try:
            online = _public(session, "onlineUsers").get("onlineUsers")
        except SessionExpired:
            raise
        except ServiceError:
            online = "暂不可用"
        return format_profile(profile, batch, credits, online) + warning


def query_unsuccessful(batch_code=None, view="all"):
    if view not in LOST_VIEWS:
        raise ServiceError("请选择有效的落选记录范围。")
    # Query only. The website has a separate acknowledgement action that changes read state.
    states = {"all": ("0", "1"), "unread": ("0",), "read": ("1",)}[view]
    rows = []
    seen = set()
    warning = ""
    with connected() as (session, profile):
        batch = batch_by_code(profile, batch_code)
        for state in states:
            try:
                result = _request_json(
                    session,
                    "GET",
                    f"{ELECTIVE}/unsuccessful.do",
                    params={
                        "isRead": state,
                        "studentCode": profile["code"],
                        "electiveBatchCode": batch["code"],
                    },
                )
                items = _rows(result)
            except SessionExpired:
                raise
            except ServiceError as error:
                if view != "all" or state != "1":
                    raise
                warning = f"只查到未读记录，已读查询未完成。{error}"
                break
            for row in items:
                key = row.get("wid") or json.dumps(row, sort_keys=True)
                if key not in seen:
                    rows.append(row)
                    seen.add(key)
    rows.sort(key=lambda row: str(row.get("deleteOperateTime") or ""), reverse=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path = ROOT / "selected_results" / f"unsuccessful_{stamp}.json"
    result = {
        "dataList": rows,
        "_batchCode": batch["code"],
        "_batchName": batch.get("name"),
        "_view": view,
        "_warning": warning,
    }
    write_json(path, result)
    return {"rows": rows, "batch": batch, "path": str(path), "warning": warning}


def selected_for_batch(session: requests.Session, student_code: str, batch_code: str) -> dict[str, Any]:
    payload = _request_json(
        session,
        "GET",
        f"{ELECTIVE}/teachingTime.do",
        params={
            "timestamp": str(int(time.time() * 1000)),
            "studentCode": student_code,
            "electiveBatchCode": batch_code,
        },
    )
    if str(payload.get("code")) != "1":
        raise ServiceError(str(payload.get("msg") or "已选课程查询失败。"))
    payload["dataList"] = _rows(payload)
    if any(
        (row.get("electiveBatchCode") and row["electiveBatchCode"] != batch_code)
        or (row.get("studentCode") and str(row["studentCode"]) != str(student_code))
        for row in payload["dataList"]
    ):
        raise ServiceError("已选排课记录与当前账号或轮次不一致。")
    return payload


def query_all_selected() -> dict[str, Any]:
    results: list[dict[str, Any] | None] = []
    errors: list[str] = []
    with connected() as (session, profile):
        batches = batch_list(profile)
        if not batches:
            raise ServiceError("学生信息中没有选课批次，请重新登录。")
        for batch in batches:
            try:
                result = selected_for_batch(session, str(profile["code"]), batch["code"])
                result["_batchCode"] = batch["code"]
                results.append(result)
            except SessionExpired:
                raise
            except ServiceError:
                results.append(None)
                errors.append(str(batch.get("name") or "未知批次"))
    if not any(results):
        raise ServiceError("所有轮次查询失败，已保留之前的课表。")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    output = ROOT / "selected_results" / f"selected_courses_{stamp}.json"
    write_json(output, results)
    text = [f"已选课程查询结果 ({stamp})", f"共查询 {len(batches)} 个批次，失败 {len(errors)} 个", ""]
    for batch, result in zip(batches, results):
        text.append(f"【{batch.get('name') or '未知批次'}】 {batch['code']}")
        text.append(schedule_text(result["dataList"]) if result else "查询失败")
        text.append("")
    output.with_suffix(".log").write_text("\n".join(text), encoding="utf-8")
    rows = unique_slots(row for result in results if result for row in result["dataList"])
    return {"classes": selected_count(rows), "count": len(rows), "failed": errors, "path": str(output)}


def submit_volunteer(
    session: requests.Session, student_code: str, class_id: str, batch_code: str, details: dict[str, str]
) -> dict[str, Any]:
    payload = {
        "data": {
            "operationType": "1",
            "studentCode": student_code,
            "electiveBatchCode": batch_code,
            "teachingClassId": class_id,
            "isMajor": str(details.get("isMajor") or "1"),
            "campus": str(details.get("campus") or "1"),
            "teachingClassType": str(details.get("teachingClassType") or "QXKC"),
        }
    }
    return _request_json(
        session,
        "POST",
        f"{ELECTIVE}/volunteer.do",
        timeout=8,
        data={"addParam": json.dumps(payload, ensure_ascii=False)},
    )


def operation_status(session, student_code):
    return _request_json(session, "POST", f"{ELECTIVE}/studentstatus.do", data={"studentCode": student_code})


def batch_is_open(session, batch_code):
    result = _request_json(
        session, "POST", f"{ELECTIVE}/batchisopen.do", params={"language": "zh_cn"}, data={"xklcdm": batch_code}
    )
    return str(result.get("msg")) == "1"


def log_submission(class_id: str, response: dict[str, Any]) -> dict[str, Any]:
    record = dict(response)
    record.setdefault("_timestamp", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    record["_teachingClassId"] = class_id
    path = ROOT / "volunteer_response.jsonl"
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def export_schedule(kind: str) -> Path:
    try:
        if kind == "pdf":
            from export_schedule_pdf import export_pdf

            return export_pdf()[0]
        if kind == "excel":
            from export_schedule_excel import export_excel

            return export_excel()[0]
        raise ServiceError("未知的课表格式。")
    except (OSError, ValueError, RuntimeError) as error:
        raise ServiceError(f"课表生成失败：{error}") from error
