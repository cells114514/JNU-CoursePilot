"""Browser helpers for the shared manual login flow."""

import re
from contextlib import contextmanager, suppress
from typing import Any
from urllib.parse import urlsplit

from courses import ROOT, ServiceError
from jnu_service import INDEX_URL, SITE, fetch_profile, make_session, write_json


@contextmanager
def login_browser():
    from selenium import webdriver
    from selenium.common.exceptions import WebDriverException
    from selenium.webdriver.chrome.options import Options

    options = Options()
    options.add_argument("--start-maximized")
    driver = None
    try:
        driver = webdriver.Chrome(options=options)
        driver.set_page_load_timeout(45)
        driver.get(INDEX_URL)
        yield driver
    except WebDriverException as error:
        raise ServiceError("浏览器登录失败，请检查 Chrome 与驱动，登录完成前请勿关闭浏览器。") from error
    finally:
        if driver is not None:
            with suppress(WebDriverException):
                driver.quit()


def ensure_portal(driver):
    url = urlsplit(driver.current_url)
    if f"{url.scheme}://{url.netloc}" != SITE:
        raise ServiceError("请完成登录并进入暨大选课系统后再验证。")


def extract_token_from_url(url):
    """从URL中提取token参数"""
    match = re.search(r"[?&]token=([a-fA-F0-9-]+)", url)
    if match:
        return match.group(1)
    return None


def collect_token_candidates(driver):
    """收集多个token候选，按可靠性排序。"""
    ensure_portal(driver)
    result = []
    seen = set()

    def add_candidate(source, value):
        if not value:
            return
        value = str(value).strip()
        if not re.fullmatch(r"[a-fA-F0-9]{32}|[a-fA-F0-9-]{36}", value):
            return
        if value in seen:
            return
        seen.add(value)
        result.append((source, value))

    with suppress(Exception):
        storage_token = driver.execute_script(
            "return sessionStorage.getItem('token') || sessionStorage.token || localStorage.getItem('token') || localStorage.token"
        )
        add_candidate("sessionStorage/localStorage", storage_token)
    add_candidate("URL", extract_token_from_url(driver.current_url))
    # Only use values explicitly associated with the site's token field.
    for value in re.findall(r"""\btoken["']?\s*[:=]\s*["']?([a-fA-F0-9-]{32,36})\b""", driver.page_source):
        add_candidate("页面内容", value)
        if len(result) >= 5:
            break

    return result


def extract_student_code_from_page(driver):
    """从当前选课页面的学生信息或页面标识提取学号。"""
    ensure_portal(driver)
    with suppress(Exception):
        code = driver.execute_script("return JSON.parse(sessionStorage.getItem('studentInfo') || '{}').code")
        if re.fullmatch(r"[0-9]{10}", str(code)):
            return str(code)
    page_source = driver.page_source
    for pattern in (r"""\buid\s*=\s*["']([0-9]{10})["']""", r"/student/([0-9]{10})\.do"):
        match = re.search(pattern, page_source)
        if match:
            return match.group(1)
    return None


def capture_login(driver: Any, manual_code: str = "", manual_token: str = "") -> dict[str, Any]:
    """Read a manually logged-in Chrome session and save only verified credentials."""
    ensure_portal(driver)

    student_code = manual_code.strip() or str(extract_student_code_from_page(driver) or "")
    if not re.fullmatch(r"[0-9]{10}", student_code):
        raise ServiceError("无法识别十位学号。请填写学号后重试。")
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
