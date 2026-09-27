"""Background workers for network and browser tasks in the GUI."""

from __future__ import annotations

import threading
import time
from datetime import datetime
from typing import Any, Callable

from PySide6.QtCore import QThread, Signal

from gui_services import (
    ServiceError,
    SessionExpired,
    capture_login,
    fetch_profile,
    load_credentials,
    log_submission,
    make_session,
    selected_for_batch,
    submit_volunteer,
    write_json,
)
from gui_data import ROOT


class JobWorker(QThread):
    result_ready = Signal(object)
    failed = Signal(str)

    def __init__(self, task: Callable[[], Any], parent: Any = None) -> None:
        super().__init__(parent)
        self.task = task

    def run(self) -> None:
        try:
            self.result_ready.emit(self.task())
        except ServiceError as error:
            self.failed.emit(str(error))
        except Exception as error:
            self.failed.emit(f"后台任务失败（{type(error).__name__}）。")


class LoginWorker(QThread):
    browser_ready = Signal()
    progress = Signal(str)
    result_ready = Signal(object)
    failed = Signal(str)

    def __init__(self, parent: Any = None) -> None:
        super().__init__(parent)
        self._continue = threading.Event()
        self._stop = threading.Event()
        self._student_code = ""
        self._token = ""

    def confirm(self, student_code: str, token: str) -> None:
        self._student_code = student_code
        self._token = token
        self._continue.set()

    def request_stop(self) -> None:
        self._stop.set()
        self._continue.set()

    def run(self) -> None:
        driver = None
        try:
            from selenium import webdriver
            from selenium.webdriver.chrome.options import Options
            from gui_services import INDEX_URL

            self.progress.emit("正在打开 Chrome…")
            options = Options()
            options.add_argument("--start-maximized")
            driver = webdriver.Chrome(options=options)
            driver.get(INDEX_URL)
            self.browser_ready.emit()
            self._continue.wait()
            if self._stop.is_set():
                return
            self.progress.emit("正在验证登录并读取学生信息…")
            info = capture_login(driver, self._student_code, self._token)
            self.result_ready.emit(info)
        except ServiceError as error:
            self.failed.emit(str(error))
        except Exception as error:
            self.failed.emit(f"浏览器登录失败（{type(error).__name__}）。请检查 Chrome 和驱动。")
        finally:
            if driver is not None:
                try:
                    driver.quit()
                except Exception:
                    pass


def _window_state(batch: dict[str, Any], now: datetime) -> str:
    def parse(value: Any) -> datetime | None:
        try:
            result = datetime.fromisoformat(str(value).replace("/", "-"))
            return result.astimezone().replace(tzinfo=None) if result.tzinfo else result
        except ValueError:
            return None

    begin = parse(batch.get("beginTime"))
    end = parse(batch.get("endTime"))
    if begin is None or end is None or end < begin:
        return "unknown"
    if begin and now < begin:
        return "future"
    if end and now > end:
        return "expired"
    return "open"


class RegistrationWorker(QThread):
    state_changed = Signal(str)
    event_ready = Signal(object)
    target_state = Signal(str, str)
    failed = Signal(str)
    completed = Signal(str)

    def __init__(self, targets: dict[str, dict[str, Any]], interval: float = 1.0, parent: Any = None) -> None:
        super().__init__(parent)
        self.targets = targets
        self.interval = max(1.0, float(interval))
        self._stop = threading.Event()
        self._running = threading.Event()
        self._running.set()
        self._last_state = ""

    def pause(self) -> None:
        self._running.clear()
        self._set_state("已暂停")

    def resume(self) -> None:
        self._running.set()
        self._set_state("运行中")

    def request_stop(self) -> None:
        self._stop.set()
        self._running.set()

    def _set_state(self, message: str) -> None:
        if message != self._last_state:
            self._last_state = message
            self.state_changed.emit(message)

    def _wait(self, seconds: float) -> bool:
        deadline = time.monotonic() + seconds
        while not self._stop.is_set():
            if not self._running.wait(0.2):
                continue
            if time.monotonic() >= deadline:
                return True
            self._stop.wait(min(0.2, deadline - time.monotonic()))
        return False

    def run(self) -> None:
        try:
            self._run_loop()
        except SessionExpired as error:
            self.failed.emit(str(error))
        except ServiceError as error:
            self.failed.emit(str(error))
        except Exception as error:
            self.failed.emit(f"提交任务失败（{type(error).__name__}）。")

    def _run_loop(self) -> None:
        if not self.targets:
            raise ServiceError("目标列表为空，请先添加教学班。")
        credentials = load_credentials()
        session = make_session(credentials.token, credentials.cookies)
        try:
            profile = fetch_profile(session, credentials.student_code)
            write_json(ROOT / "student_info.json", profile)
            batches = {
                str(batch.get("code") or ""): batch
                for batch in profile.get("electiveBatchList") or []
                if isinstance(batch, dict)
            }
            for class_id, target in self.targets.items():
                if target.get("batch") not in batches:
                    raise ServiceError(f"教学班 {class_id} 的批次不在当前学生资料中。")
                if _window_state(batches[str(target["batch"])], datetime.now()) == "unknown":
                    raise ServiceError(f"教学班 {class_id} 的批次开放时间缺失或无效，请核对学生资料。")
                details = target.get("details") or {}
                if str(details.get("isMajor")) not in {"0", "1"} or not details.get("campus") or not details.get("teachingClassType"):
                    raise ServiceError(f"教学班 {class_id} 缺少课程类别、校区或教学班类型。")

            class_ids = list(self.targets)
            complete: set[str] = set()
            pending: dict[str, dict[str, float | int]] = {}
            cooldowns: dict[str, float] = {}
            cursor = 0
            self._set_state("运行中")
            while not self._stop.is_set() and len(complete) < len(class_ids):
                if not self._wait(0):
                    break
                now_mono = time.monotonic()
                for class_id, item in list(pending.items()):
                    if now_mono < item["due"]:
                        continue
                    target = self.targets[class_id]
                    batch_code = str(target["batch"])
                    try:
                        selected = selected_for_batch(session, credentials.student_code, batch_code)
                        found = any(
                            str(row.get("teachingClassID") or "") == class_id
                            for row in selected.get("dataList") or []
                            if isinstance(row, dict)
                        )
                    except SessionExpired:
                        raise
                    except ServiceError:
                        found = False
                    if found:
                        pending.pop(class_id, None)
                        complete.add(class_id)
                        self.target_state.emit(class_id, "已选中（已核实）")
                    elif item["checks"] >= 3:
                        pending.pop(class_id, None)
                        self.target_state.emit(class_id, "未核实到结果，恢复提交")
                    else:
                        item["checks"] += 1
                        item["due"] = time.monotonic() + 10

                if len(complete) == len(class_ids):
                    break

                chosen = None
                now = datetime.now()
                for _ in class_ids:
                    class_id = class_ids[cursor % len(class_ids)]
                    cursor += 1
                    if class_id in complete or class_id in pending or time.monotonic() < cooldowns.get(class_id, 0):
                        continue
                    batch = batches[str(self.targets[class_id]["batch"])]
                    if _window_state(batch, now) == "open":
                        chosen = class_id
                        break
                if chosen is None:
                    remaining = [class_id for class_id in class_ids if class_id not in complete]
                    if not pending and all(_window_state(batches[str(self.targets[cid]["batch"])], now) == "expired" for cid in remaining):
                        self.completed.emit("所有剩余目标的选课轮次均已结束。")
                        return
                    self._set_state("等待批次开放或核实结果")
                    if not self._wait(2):
                        break
                    continue

                self._set_state("运行中")
                target = self.targets[chosen]
                try:
                    response = submit_volunteer(session, credentials.student_code, chosen, str(target["batch"]), target["details"])
                except SessionExpired:
                    raise
                except ServiceError as error:
                    response = {"code": "", "msg": str(error), "_localError": True}
                record = log_submission(chosen, response)
                self.event_ready.emit(record)
                message = str(response.get("msg") or "")
                if str(response.get("code")) == "1" or "已经存在选课结果" in message:
                    pending[chosen] = {"checks": 0, "due": 0}
                    self.target_state.emit(chosen, "请求已接受，待核实")
                elif "开放时间" in message:
                    cooldowns[chosen] = time.monotonic() + 15
                if not self._wait(self.interval):
                    break

            self.completed.emit("已停止。" if self._stop.is_set() else "所有目标均已核实选中。")
        finally:
            session.close()
