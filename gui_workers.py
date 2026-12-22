"""Background workers for network and browser tasks in the GUI."""

from __future__ import annotations

import threading
from typing import Any, Callable

from PySide6.QtCore import QThread, Signal

from courses import ServiceError
from login import capture_login, login_browser
from registration import Registration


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
        try:
            self.progress.emit("正在打开 Chrome…")
            with login_browser() as driver:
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


class RegistrationWorker(QThread):
    state_changed = Signal(str)
    event_ready = Signal(object)
    target_state = Signal(str, str)
    failed = Signal(str)
    completed = Signal(str)

    def __init__(self, targets, interval=1.0, parent=None, *, once=False, student_code=None, from_saved=False):
        super().__init__(parent)
        self.task = Registration(
            targets,
            interval,
            once=once,
            student_code=student_code,
            from_saved=from_saved,
            state=self.state_changed.emit,
            event=self.event_ready.emit,
            status=self.target_state.emit,
        )

    def pause(self):
        self.task.pause()

    def resume(self):
        self.task.resume()

    def request_stop(self):
        self.task.stop()

    def run(self):
        try:
            self.completed.emit(self.task.run().message)
        except ServiceError as error:
            self.failed.emit(str(error))
        except Exception as error:
            self.failed.emit(f"提交任务失败（{type(error).__name__}），请核对已选结果。")
