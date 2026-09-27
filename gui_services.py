"""Network operations used by the desktop GUI.

All functions here are synchronous. GUI workers call them off the UI thread.
Nothing in this module makes a request during import.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

from gui_data import ROOT


SITE = "https://jwxk.jnu.edu.cn"
API = f"{SITE}/xsxkapp/sys/xsxkapp"
INDEX_URL = f"{API}/*default/index.do"
ELECTIVE = f"{API}/elective"


class ServiceError(Exception):
    """An error whose message is safe to show in the GUI."""


class SessionExpired(ServiceError):
    pass


@dataclass(frozen=True)
class Credentials:
    student_code: str
    token: str
    cookies: dict[str, str]


def read_json(path: Path, fallback: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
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


def load_credentials() -> Credentials:
    profile = read_json(ROOT / "student_info.json", {})
    token_file = read_json(ROOT / "token.json", {})
    cookies = read_json(ROOT / "cookies.json", {})
    student_code = str(profile.get("code") or "") if isinstance(profile, dict) else ""
    token = str(token_file.get("token") or "") if isinstance(token_file, dict) else ""
    if not student_code or not token or not isinstance(cookies, dict):
        raise ServiceError("缺少登录资料。请先在准备页完成登录。")
    return Credentials(student_code, token, {str(k): str(v) for k, v in cookies.items() if k})


def make_session(token: str, cookies: dict[str, str]) -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "X-Requested-With": "XMLHttpRequest",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "Origin": SITE,
        "Referer": f"{API}/*default/grablessons.do?token={token}",
        "token": token,
        "language": "zh_cn",
    })
    session.cookies.update({**{k: v for k, v in cookies.items() if k}, "token": token})
    return session


def _request_json(session: requests.Session, method: str, url: str, **kwargs: Any) -> dict[str, Any]:
    try:
        response = session.request(method, url, allow_redirects=False, timeout=kwargs.pop("timeout", 15), **kwargs)
    except requests.Timeout as error:
        raise ServiceError("请求超时，请稍后重试。") from error
    except requests.RequestException as error:
        raise ServiceError("网络请求失败，请检查连接后重试。") from error
    if response.status_code in {301, 302, 303, 307, 308}:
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
    if payload.get("keyExpired") or "未查询到登录信息" in message or "身份不一致" in message:
        raise SessionExpired("登录状态已失效，请重新登录。")
    return payload


def fetch_profile(session: requests.Session, student_code: str) -> dict[str, Any]:
    payload = _request_json(session, "GET", f"{API}/student/{student_code}.do", params={"timestamp": "1"})
    if str(payload.get("code")) != "1" or not isinstance(payload.get("data"), dict):
        raise ServiceError(str(payload.get("msg") or "学生信息验证失败。"))
    info = payload["data"]
    if str(info.get("code") or "") != student_code:
        raise ServiceError("登录账号与输入的学号不一致。")
    return info


def validate_saved_session() -> dict[str, Any]:
    credentials = load_credentials()
    with make_session(credentials.token, credentials.cookies) as session:
        info = fetch_profile(session, credentials.student_code)
    write_json(ROOT / "student_info.json", info)
    return info


def capture_login(driver: Any, manual_code: str = "", manual_token: str = "") -> dict[str, Any]:
    """Read a manually logged-in Chrome session and save only verified credentials."""
    from get_cookies import collect_token_candidates, extract_student_code_from_page

    student_code = manual_code.strip() or str(extract_student_code_from_page(driver) or "")
    if not re.fullmatch(r"\d{10}", student_code):
        raise ServiceError("无法识别十位学号。请在准备页填写学号后重新登录。")
    cookies = {
        str(item.get("name")): str(item.get("value"))
        for item in driver.get_cookies()
        if item.get("name") and item.get("value") is not None
    }
    candidates = [manual_token.strip()] if manual_token.strip() else []
    candidates.extend(token for _, token in collect_token_candidates(driver))
    if not candidates:
        raise ServiceError("无法提取 token。请进入选课系统页面后重试，或填写备用 token。")

    for token in dict.fromkeys(candidates):
        try:
            with make_session(token, cookies) as session:
                info = fetch_profile(session, student_code)
        except ServiceError:
            continue
        write_json(ROOT / "cookies.json", cookies)
        write_json(ROOT / "token.json", {"token": token})
        write_json(ROOT / "student_info.json", info)
        return info
    raise ServiceError("登录会话未通过学生信息验证，请确认已经进入选课系统。")


def _query_content(filters: dict[str, Any], keyword: str) -> str:
    sxdm = read_json(ROOT / "SXDM.json", {})
    sxdm = sxdm if isinstance(sxdm, dict) else {}
    parts = []
    for key, value in filters.items():
        if not value:
            continue
        mapping = sxdm.get(key, {})
        translated = mapping.get(value, value) if isinstance(mapping, dict) else value
        parts.append(f"{key}:{translated}")
    return ",".join(parts) + "," + keyword


def query_courses(config: dict[str, Any]) -> dict[str, Any]:
    credentials = load_credentials()
    with make_session(credentials.token, credentials.cookies) as session:
        profile = fetch_profile(session, credentials.student_code)
        write_json(ROOT / "student_info.json", profile)
        current_batches = {str(batch.get("code") or "") for batch in profile.get("electiveBatchList") or []}
        if str(config.get("electiveBatchCode") or "") not in current_batches:
            raise ServiceError("所选批次不在当前学生资料中，请重新选择。")
        payload = {
            "data": {
                "studentCode": credentials.student_code,
                "campus": str(config.get("campus") or ""),
                "electiveBatchCode": str(config.get("electiveBatchCode") or ""),
                "isMajor": str(config.get("isMajor") or "1"),
                "teachingClassType": str(config.get("teachingClassType") or "QXKC"),
                "queryContent": _query_content(config.get("filters") or {}, str(config.get("searchName") or "")),
            },
            "pageSize": str(config.get("pageSize") or "10"),
            "pageNumber": str(config.get("pageNumber") or "0"),
            "order": str(config.get("order") or ""),
        }
        result = _request_json(session, "POST", f"{ELECTIVE}/publicCourse.do", data={"querySetting": json.dumps(payload, ensure_ascii=False)})
    if str(result.get("code")) != "1":
        raise ServiceError(str(result.get("msg") or "课程查询失败。"))

    result["_guiConfig"] = {
        key: config.get(key)
        for key in ("electiveBatchCode", "isMajor", "campus", "teachingClassType", "searchName", "pageNumber")
    }
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    keyword = re.sub(r"[^\w-]", "_", str(config.get("searchName") or "query"))[:32] or "query"
    directory = ROOT / "query_results"
    output = directory / f"course_query_{keyword}_{stamp}.json"
    write_json(output, result)
    from query_course import format_course_list
    rows = result.get("dataList") or []
    total = int(result.get("totalCount") or 0)
    page_size = max(1, int(config.get("pageSize") or 10))
    summary = format_course_list(rows) + f"\n总记录数: {total}  |  总页数: {(total + page_size - 1) // page_size}\n"
    output.with_suffix(".log").write_text(summary, encoding="utf-8")
    write_json(ROOT / "query_config.json", config)
    return {"count": len(rows), "total": total, "path": str(output)}


def selected_for_batch(session: requests.Session, student_code: str, batch_code: str) -> dict[str, Any]:
    payload = _request_json(session, "GET", f"{ELECTIVE}/teachingTime.do", params={
        "timestamp": str(int(time.time() * 1000)),
        "studentCode": student_code,
        "electiveBatchCode": batch_code,
    })
    if str(payload.get("code")) != "1":
        raise ServiceError(str(payload.get("msg") or "已选课程查询失败。"))
    return payload


def query_all_selected() -> dict[str, Any]:
    credentials = load_credentials()
    results: list[dict[str, Any] | None] = []
    errors: list[str] = []
    with make_session(credentials.token, credentials.cookies) as session:
        profile = fetch_profile(session, credentials.student_code)
        write_json(ROOT / "student_info.json", profile)
        batches = profile.get("electiveBatchList") or []
        if not batches:
            raise ServiceError("学生信息中没有选课批次，请重新登录。")
        for batch in batches:
            try:
                results.append(selected_for_batch(session, credentials.student_code, str(batch.get("code") or "")))
            except SessionExpired:
                raise
            except ServiceError:
                results.append(None)
                errors.append(str(batch.get("name") or "未知批次"))
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output = ROOT / "selected_results" / f"selected_courses_{stamp}.json"
    write_json(output, results)
    from query_selected import format_course_list
    text = [f"已选课程查询结果 ({stamp})", f"共查询 {len(batches)} 个批次，失败 {len(errors)} 个", ""]
    for batch, result in zip(batches, results):
        text.append(f"【{batch.get('name') or '未知批次'}】")
        text.append(format_course_list(result.get("dataList") or []) if result else "查询失败")
        text.append("")
    output.with_suffix(".log").write_text("\n".join(text), encoding="utf-8")
    count = sum(len(result.get("dataList") or []) for result in results if result)
    return {"count": count, "failed": errors, "path": str(output)}


def submit_volunteer(session: requests.Session, student_code: str, class_id: str, batch_code: str, details: dict[str, str]) -> dict[str, Any]:
    payload = {"data": {
        "operationType": "1",
        "studentCode": student_code,
        "electiveBatchCode": batch_code,
        "teachingClassId": class_id,
        "isMajor": str(details.get("isMajor") or "1"),
        "campus": str(details.get("campus") or "1"),
        "teachingClassType": str(details.get("teachingClassType") or "QXKC"),
    }}
    return _request_json(session, "POST", f"{ELECTIVE}/volunteer.do", timeout=8, data={"addParam": json.dumps(payload, ensure_ascii=False)})


def log_submission(class_id: str, response: dict[str, Any]) -> dict[str, Any]:
    record = dict(response)
    record["_timestamp"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    record["_teachingClassId"] = class_id
    path = ROOT / "volunteer_response.jsonl"
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def export_schedule(kind: str) -> Path:
    inputs = list((ROOT / "selected_results").glob("selected_courses_*.json"))
    if not inputs:
        raise ServiceError("请先在线查询已选课程，再生成课表。")
    source = max(inputs, key=lambda path: path.stat().st_mtime)
    try:
        if kind == "pdf":
            from export_schedule_pdf import draw_schedule, load_courses
            courses = load_courses(source)
            destination = ROOT / "selected_results" / "course_schedule.pdf"
            draw_schedule(destination, courses, "a4")
        elif kind == "excel":
            from export_schedule_excel import detect_week_count, export_workbook, load_courses
            courses, school_term, _ = load_courses(source)
            if not courses:
                raise ServiceError("当前已选结果没有可绘制的课程。")
            destination = ROOT / "selected_results" / "course_schedule_all_weeks.xlsx"
            export_workbook(destination, courses, detect_week_count(courses), school_term)
        else:
            raise ServiceError("未知的课表格式。")
    except (OSError, ValueError, RuntimeError) as error:
        raise ServiceError(f"课表生成失败：{error}") from error
    return destination
