"""Desktop GUI for the JNU course selection workflow."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPropertyAnimation, QTimer, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFontDatabase
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractScrollArea,
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollBar,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gui_data import DEFAULT_TARGET_DETAILS, ROOT, Snapshot, save_targets, week_active
from gui_services import export_schedule, query_all_selected, query_courses, read_json, validate_saved_session
from gui_workers import JobWorker, LoginWorker, RegistrationWorker


STYLE = """
QWidget { background: #F4F7FB; color: #1C2B45; font-family: "Microsoft YaHei UI"; font-size: 13px; }
QLabel { background: transparent; }
QMainWindow, QStackedWidget { background: #F4F7FB; }
QFrame#Sidebar { background: #10233F; border: 0; }
QFrame#Card { background: #FFFFFF; border: 1px solid #E5ECF5; border-radius: 16px; }
QFrame#SoftCard { background: #EEF5FF; border: 1px solid #DCE9FB; border-radius: 14px; }
QLabel#SidebarNote { background: transparent; color: #93A8C6; font-size: 11px; }
QLabel#PageTitle { font-size: 25px; font-weight: 700; }
QLabel#PageSub { color: #718098; font-size: 12px; }
QLabel#SectionTitle { font-size: 17px; font-weight: 700; }
QLabel#Metric { font-size: 27px; font-weight: 700; color: #173F7B; }
QLabel#Muted { color: #7B8BA2; font-size: 12px; }
QLabel#Body { color: #53657F; line-height: 1.5; }
QLabel#Code { color: #5D75A0; font-size: 11px; }
QLabel#Pill { padding: 5px 10px; border-radius: 10px; font-size: 11px; font-weight: 600; }
QLabel#Pill[tone="blue"] { background: #E5F0FF; color: #2762B4; }
QLabel#Pill[tone="green"] { background: #E1F7ED; color: #18865C; }
QLabel#Pill[tone="amber"] { background: #FFF2D8; color: #A46A12; }
QLabel#Pill[tone="red"] { background: #FFE8E9; color: #B44B56; }
QLabel#Pill[tone="gray"] { background: #EDF1F6; color: #6F819A; }
QPushButton { background: #FFFFFF; border: 1px solid #D9E3EF; border-radius: 9px; padding: 8px 13px; color: #28415F; font-weight: 600; }
QPushButton:hover { background: #EDF5FF; border-color: #A9C7EE; }
QPushButton:disabled { color: #9BA9BA; background: #F3F5F8; border-color: #E1E7EE; }
QPushButton[kind="primary"] { background: #2869CF; color: white; border-color: #2869CF; }
QPushButton[kind="primary"]:hover { background: #1E5CB9; }
QPushButton[kind="primary"]:disabled { color: #9BA9BA; background: #F3F5F8; border-color: #E1E7EE; }
QPushButton[kind="subtle"] { background: transparent; border-color: transparent; color: #2C69B9; }
QPushButton[nav="true"] { background: transparent; border: none; color: #AFC0D6; text-align: left; padding: 12px 18px; border-radius: 10px; font-size: 14px; }
QPushButton[nav="true"]:hover { background: #1B3557; color: white; }
QPushButton[nav="true"]:checked { background: #2B6BCD; color: white; }
QLineEdit, QComboBox, QSpinBox { background: #FFFFFF; border: 1px solid #D9E3EF; border-radius: 9px; padding: 8px 10px; min-height: 20px; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border-color: #2B70D4; }
QTableWidget { background: #FFFFFF; border: 0; gridline-color: #ECF1F6; selection-background-color: #EBF3FF; selection-color: #173F7B; alternate-background-color: #FAFCFF; }
QHeaderView::section { background: #F7FAFD; color: #73839B; border: none; border-bottom: 1px solid #E6EDF5; padding: 10px; font-size: 12px; font-weight: 700; }
QTableWidget::item { padding-left: 8px; padding-right: 8px; }
QTabWidget::pane { background: white; border: 1px solid #E5ECF5; border-radius: 10px; }
QTabBar::tab { background: #F4F7FB; padding: 10px 18px; color: #70829B; }
QTabBar::tab:selected { background: white; color: #2869CF; font-weight: 700; }
QStatusBar { background: #F4F7FB; color: #7D8BA0; font-size: 11px; }
"""


def label(text: str, role: str | None = None, wrap: bool = False) -> QLabel:
    item = QLabel(text)
    if role:
        item.setObjectName(role)
    item.setWordWrap(wrap)
    return item


def pill(text: str, tone: str = "blue") -> QLabel:
    item = label(text, "Pill")
    item.setProperty("tone", tone)
    item.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return item


def button(text: str, kind: str | None = None) -> QPushButton:
    item = QPushButton(text)
    if kind:
        item.setProperty("kind", kind)
    item.setCursor(Qt.CursorShape.PointingHandCursor)
    return item


def table_action(*controls: QPushButton) -> QWidget:
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(4, 4, 4, 4)
    layout.setSpacing(2)
    for control in controls:
        layout.addWidget(control)
        control.setMinimumWidth(62)
        control.setMaximumHeight(34)
    return holder


def card(soft: bool = False) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("SoftCard" if soft else "Card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(20, 18, 20, 18)
    layout.setSpacing(12)
    return frame, layout


def make_table(headers: list[str], row_height: int = 52) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    table.verticalHeader().hide()
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    table.setWordWrap(True)
    table.setProperty("row_height", row_height)
    return table


class SmoothWheelFilter(QObject):
    """Animate mouse-wheel movement while leaving touchpad pixel events native."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() != QEvent.Type.Wheel or not isinstance(watched, QWidget):
            return False
        if not event.pixelDelta().isNull():
            return False

        area: QWidget | None = watched
        while area is not None and not isinstance(area, QAbstractScrollArea):
            area = area.parentWidget()
        if not isinstance(area, QAbstractScrollArea):
            return False

        delta = event.angleDelta()
        horizontal = bool(delta.x()) or bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        wheel_delta = delta.x() if delta.x() else delta.y()
        if not wheel_delta:
            return False

        if isinstance(area, QAbstractItemView):
            mode = QAbstractItemView.ScrollMode.ScrollPerPixel
            if horizontal:
                area.setHorizontalScrollMode(mode)
            else:
                area.setVerticalScrollMode(mode)
        bar: QScrollBar = area.horizontalScrollBar() if horizontal else area.verticalScrollBar()
        if bar.maximum() <= bar.minimum():
            return False

        animation = bar.findChild(QPropertyAnimation, "smoothWheelAnimation")
        if animation is None:
            animation = QPropertyAnimation(bar, b"value", bar)
            animation.setObjectName("smoothWheelAnimation")
            animation.setDuration(210)
            animation.setEasingCurve(QEasingCurve.Type.OutCubic)

        lines = max(1, QApplication.wheelScrollLines())
        pixels_per_notch = max(56, area.fontMetrics().lineSpacing() * lines)
        previous = bar.property("smoothWheelTarget") if animation.state() == QPropertyAnimation.State.Running else bar.value()
        target = round(int(previous) - wheel_delta / 120 * pixels_per_notch)
        target = max(bar.minimum(), min(bar.maximum(), target))
        bar.setProperty("smoothWheelTarget", target)
        animation.stop()
        animation.setStartValue(bar.value())
        animation.setEndValue(target)
        animation.start()
        return True


def cell(text: object, color: str | None = None) -> QTableWidgetItem:
    item = QTableWidgetItem(str(text or ""))
    if color:
        item.setForeground(QColor(color))
    return item


def file_time(path: Path | None) -> str:
    if not path:
        return "暂无本地记录"
    return datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")


class TargetDialog(QDialog):
    def __init__(self, snapshot: Snapshot, class_id: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("编辑教学班" if class_id else "添加教学班")
        self.setMinimumWidth(560)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addWidget(label("教学班 ID", "SectionTitle"))
        self.class_id = QLineEdit()
        self.class_id.setPlaceholderText("输入教学班 ID")
        self.class_id.setText(class_id)
        self.class_id.setReadOnly(bool(class_id))
        layout.addWidget(self.class_id)
        layout.addWidget(label("所属选课轮次", "SectionTitle"))
        self.batch = QComboBox()
        self.batch.view().setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        for entry in snapshot.batches:
            code = str(entry.get("code") or "")
            if code:
                self.batch.addItem(f"{entry.get('name') or '未命名批次'}  ·  {code}", code)
        if class_id:
            index = self.batch.findData(snapshot.targets.get(class_id))
            if index >= 0:
                self.batch.setCurrentIndex(index)
            else:
                self.batch.insertItem(0, f"原批次 {snapshot.targets.get(class_id)} 不在当前资料中", None)
                self.batch.setCurrentIndex(0)
        layout.addWidget(self.batch)
        self.batch_code = QLineEdit()
        self.batch_code.setReadOnly(True)
        self.batch_code.setPlaceholderText("请选择选课批次")
        self.batch_code.setToolTip("可选中并复制完整批次码")
        self.batch.currentIndexChanged.connect(
            lambda: self.batch_code.setText(str(self.batch.currentData() or ""))
        )
        self.batch_code.setText(str(self.batch.currentData() or snapshot.targets.get(class_id, "")))
        layout.addWidget(self.batch_code)
        layout.addWidget(label("每门课只需填写教学班 ID 和对应的选课批次。", "Muted", True))
        actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        actions.accepted.connect(self._accept_checked)
        actions.rejected.connect(self.reject)
        layout.addWidget(actions)

    def _accept_checked(self) -> None:
        if not self.class_id.text().strip().isdigit():
            QMessageBox.warning(self, "教学班 ID 无效", "请输入数字形式的教学班 ID。")
            return
        if self.batch.currentData() is None:
            QMessageBox.warning(self, "缺少批次", "请先读取学生信息中的选课批次。")
            return
        self.accept()


class MainWindow(QMainWindow):
    PAGE_NAMES = ["准备", "找课", "目标与运行", "已选与课表"]
    PAGE_SUBS = [
        "检查本地登录资料和选课轮次",
        "在线查询课程并管理查询结果",
        "管理目标课程并控制选课提交",
        "在线核对已选课程并导出课表",
    ]

    def __init__(self) -> None:
        super().__init__()
        self.snapshot = Snapshot.load()
        self.setWindowTitle("JNU_")
        self.resize(1390, 870)
        self.setMinimumSize(1120, 720)
        self._jobs: list[JobWorker] = []
        self.login_worker: LoginWorker | None = None
        self.login_browser_ready = False
        self.registration_worker: RegistrationWorker | None = None
        self.session_verified = False
        self.live_target_states: dict[str, str] = {}
        self.run_status_text = "就绪"
        self._closing = False
        self.run_paused = False

        root = QWidget()
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.setCentralWidget(root)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(212)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(18, 26, 18, 22)
        side.setSpacing(10)
        side.addSpacing(24)
        self.nav_buttons: list[QPushButton] = []
        for index, title in enumerate(self.PAGE_NAMES):
            nav = button(f"{index + 1:02d}   {title}")
            nav.setProperty("nav", True)
            nav.setCheckable(True)
            nav.clicked.connect(lambda checked=False, number=index: self.set_page(number))
            self.nav_buttons.append(nav)
            side.addWidget(nav)
        side.addStretch()
        side.addWidget(label("点击开始后才会发送选课请求", "SidebarNote", True))
        try:
            version = (ROOT / "VERSION").read_text(encoding="utf-8").strip() or "unknown"
        except OSError:
            version = "unknown"
        side.addWidget(label(f"VERSION {version}", "SidebarNote"))
        outer.addWidget(sidebar)

        area = QWidget()
        content = QVBoxLayout(area)
        content.setContentsMargins(32, 27, 32, 16)
        content.setSpacing(20)
        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(4)
        self.page_title = label("", "PageTitle")
        self.page_sub = label("", "PageSub")
        title_box.addWidget(self.page_title)
        title_box.addWidget(self.page_sub)
        header.addLayout(title_box)
        header.addStretch()
        header.addWidget(pill("●  本地桌面版", "blue"))
        refresh = button("刷新本地数据")
        refresh.clicked.connect(self.refresh)
        header.addWidget(refresh)
        content.addLayout(header)
        self.stack = QStackedWidget()
        content.addWidget(self.stack, 1)
        outer.addWidget(area, 1)
        self.statusBar().showMessage("登录、查询和提交只在点击相应按钮后访问教务系统。")
        self._rebuild_pages()
        self.set_page(0)

    def set_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.page_title.setText(self.PAGE_NAMES[index])
        self.page_sub.setText(self.PAGE_SUBS[index])
        for number, nav in enumerate(self.nav_buttons):
            nav.setChecked(number == index)

    def refresh(self) -> None:
        page = self.stack.currentIndex()
        self.snapshot = Snapshot.load()
        self._rebuild_pages()
        self.set_page(max(page, 0))
        self.statusBar().showMessage("已重新读取本地文件。", 4000)

    def _targets_ready(self) -> bool:
        known = {str(batch.get("code") or "") for batch in self.snapshot.batches}
        return bool(self.snapshot.targets) and all(code in known for code in self.snapshot.targets.values())

    def _start_job(self, task, on_result, control: QPushButton | None = None) -> None:
        if control:
            control.setEnabled(False)
        worker = JobWorker(task, self)
        self._jobs.append(worker)
        worker.result_ready.connect(on_result)
        worker.failed.connect(self._show_service_error)

        def cleanup() -> None:
            if control:
                try:
                    control.setEnabled(True)
                except RuntimeError:
                    pass
            if worker in self._jobs:
                self._jobs.remove(worker)
            worker.deleteLater()

        worker.finished.connect(cleanup)
        worker.start()

    def _show_service_error(self, message: str) -> None:
        if "登录" in message or "会话" in message:
            self.session_verified = False
        self.statusBar().showMessage(message, 10000)
        QMessageBox.warning(self, "操作未完成", message)

    def closeEvent(self, event) -> None:
        active = [worker for worker in self._jobs if worker.isRunning()]
        if self.login_worker and self.login_worker.isRunning():
            self.login_worker.request_stop()
            active.append(self.login_worker)
        if self.registration_worker and self.registration_worker.isRunning():
            self.registration_worker.request_stop()
            active.append(self.registration_worker)
        if active:
            event.ignore()
            if not self._closing:
                self._closing = True
                self.statusBar().showMessage("正在结束后台任务…")
                self._close_timer = QTimer(self)
                self._close_timer.timeout.connect(self.close)
                self._close_timer.start(250)
            return
        super().closeEvent(event)

    def _commit_targets(self, updated: dict[str, str], page: int) -> bool:
        try:
            save_targets(updated)
        except OSError as error:
            QMessageBox.critical(self, "保存目标失败", f"无法更新 course_batch.json：{error}")
            return False
        self.refresh()
        self.set_page(page)
        return True

    def _rebuild_pages(self) -> None:
        while self.stack.count():
            old = self.stack.widget(0)
            self.stack.removeWidget(old)
            old.deleteLater()
        self.stack.addWidget(self._build_ready())
        self.stack.addWidget(self._build_search())
        self.stack.addWidget(self._build_run())
        self.stack.addWidget(self._build_schedule())

    def _build_ready(self) -> QWidget:
        page = QWidget()
        body = QVBoxLayout(page)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(18)

        hero, hero_box = card(True)
        row = QHBoxLayout()
        hero_title = QVBoxLayout()
        hero_title.addWidget(label("从这里开始准备选课", "PageTitle"))
        hero_title.addWidget(label("登录资料、选课轮次、目标教学班都能在这里检查。", "Body"))
        row.addLayout(hero_title)
        row.addStretch()
        row.addWidget(pill("已读取本地资料" if self.snapshot.profile else "尚无学生资料", "green" if self.snapshot.profile else "amber"))
        hero_box.addLayout(row)
        body.addWidget(hero)

        pair = QHBoxLayout()
        pair.setSpacing(18)
        login_card, login = card()
        login.addWidget(label("01  登录资料", "SectionTitle"))
        credential_text = "本地凭据文件已保存" if self.snapshot.has_credentials else "尚未找到本地凭据文件"
        login.addWidget(pill("会话已验证" if self.session_verified else credential_text, "green" if self.session_verified else "amber"), 0, Qt.AlignmentFlag.AlignLeft)
        self.login_state = label("本地文件存在不代表会话有效。" if not self.session_verified else "当前会话已通过学生信息接口验证。", "Body", True)
        login.addWidget(self.login_state)
        login.addSpacing(8)
        login.addWidget(label("打开 Chrome 后手动登录，进入选课系统页面，再点击“完成登录并验证”。", "Body", True))
        self.student_code_input = QLineEdit()
        self.student_code_input.setPlaceholderText("备用学号（自动识别失败时填写，十位数字）")
        login.addWidget(self.student_code_input)
        self.token_input = QLineEdit()
        self.token_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.token_input.setPlaceholderText("备用 token（自动提取失败时填写）")
        login.addWidget(self.token_input)
        actions = QHBoxLayout()
        self.start_login_button = button("打开 Chrome 登录", "primary")
        self.start_login_button.setEnabled(not (self.login_worker and self.login_worker.isRunning()))
        self.start_login_button.clicked.connect(self._start_login)
        actions.addWidget(self.start_login_button)
        self.confirm_login_button = button("完成登录并验证")
        self.confirm_login_button.setEnabled(self.login_browser_ready)
        self.confirm_login_button.clicked.connect(self._confirm_login)
        actions.addWidget(self.confirm_login_button)
        login.addLayout(actions)
        verify = button("验证已保存的会话")
        verify.clicked.connect(lambda: self._verify_saved_session(verify))
        login.addWidget(verify, 0, Qt.AlignmentFlag.AlignLeft)
        login.addStretch()
        pair.addWidget(login_card, 1)

        batches_card, batches = card()
        batches.addWidget(label("02  可用选课轮次", "SectionTitle"))
        batch_scroll = QScrollArea()
        batch_scroll.setWidgetResizable(True)
        batch_scroll.setFrameShape(QFrame.Shape.NoFrame)
        batch_scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        batch_content = QWidget()
        batch_list = QVBoxLayout(batch_content)
        batch_list.setContentsMargins(0, 0, 6, 0)
        batch_list.setSpacing(8)
        if not self.snapshot.batches:
            batch_list.addWidget(label("暂无轮次。登录并获取学生信息后显示。", "Body", True))
        for entry in self.snapshot.batches:
            name = str(entry.get("name") or "未命名批次")
            batch_list.addWidget(label(name, "SectionTitle", True))
            description = f"{entry.get('typeName') or '类型未知'}   ·   {entry.get('beginTime') or '?'} — {entry.get('endTime') or '?'}"
            batch_list.addWidget(label(description, "Muted", True))
            code_label = label(f"批次码 {entry.get('code') or '—'}", "Code", True)
            code_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            batch_list.addWidget(code_label)
            batch_list.addSpacing(4)
        batch_list.addStretch()
        batch_scroll.setWidget(batch_content)
        batches.addWidget(batch_scroll, 1)
        pair.addWidget(batches_card, 1)
        body.addLayout(pair, 1)

        footer, footer_box = card()
        footer_box.addWidget(label("准备清单", "SectionTitle"))
        checks = [
            ("本地学生资料", bool(self.snapshot.profile)),
            ("选课批次", bool(self.snapshot.batches)),
            ("目标教学班", bool(self.snapshot.targets)),
            ("历史已选结果", bool(self.snapshot.selected_rows)),
        ]
        check_row = QHBoxLayout()
        for title, okay in checks:
            check_row.addWidget(pill(f"{'✓' if okay else '○'}  {title}", "green" if okay else "gray"))
        check_row.addStretch()
        footer_box.addLayout(check_row)
        body.addWidget(footer)
        return page

    def _start_login(self) -> None:
        if self.login_worker and self.login_worker.isRunning():
            return
        worker = LoginWorker(self)
        self.login_worker = worker
        self.login_browser_ready = False
        self.start_login_button.setEnabled(False)
        worker.progress.connect(self.login_state.setText)
        worker.browser_ready.connect(self._login_browser_open)
        worker.result_ready.connect(self._login_succeeded)
        worker.failed.connect(self._show_service_error)
        worker.finished.connect(self._login_finished)
        worker.start()

    def _login_browser_open(self) -> None:
        self.login_browser_ready = True
        self.confirm_login_button.setEnabled(True)
        self.login_state.setText("请在 Chrome 中完成登录，进入选课系统后再返回此处确认。")

    def _confirm_login(self) -> None:
        if not self.login_worker or not self.login_browser_ready:
            return
        self.confirm_login_button.setEnabled(False)
        self.login_browser_ready = False
        self.login_worker.confirm(self.student_code_input.text(), self.token_input.text())

    def _login_succeeded(self, info: object) -> None:
        self.session_verified = True
        self.refresh()
        self.set_page(0)
        self.login_state.setText("登录已验证，学生资料及选课批次已更新。")

    def _login_finished(self) -> None:
        if self.login_worker:
            self.login_worker.deleteLater()
        self.login_worker = None
        self.login_browser_ready = False
        self.start_login_button.setEnabled(True)
        self.confirm_login_button.setEnabled(False)

    def _verify_saved_session(self, control: QPushButton) -> None:
        self.login_state.setText("正在验证已保存的会话…")
        def done(info: object) -> None:
            self.session_verified = True
            self.refresh()
            self.set_page(0)
            self.login_state.setText("当前会话已通过学生信息接口验证。")
        self._start_job(validate_saved_session, done, control)

    def _build_search(self) -> QWidget:
        page = QWidget()
        body = QVBoxLayout(page)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(16)
        defaults = read_json(ROOT / "query_config.json", {})
        defaults = defaults if isinstance(defaults, dict) else {}
        search_card, search_box = card(True)
        search_box.addWidget(label("在线查询课程", "SectionTitle"))
        search_row = QHBoxLayout()
        self.online_keyword = QLineEdit(str(defaults.get("searchName") or ""))
        self.online_keyword.setPlaceholderText("课程名称关键词，可留空")
        search_row.addWidget(self.online_keyword, 2)
        self.search_batch = QComboBox()
        self.search_batch.view().setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        for batch in self.snapshot.batches:
            code = str(batch.get("code") or "")
            if code:
                self.search_batch.addItem(str(batch.get("name") or "未命名批次"), code)
        preferred = self.search_batch.findData(defaults.get("electiveBatchCode"))
        if preferred >= 0:
            self.search_batch.setCurrentIndex(preferred)
        search_row.addWidget(self.search_batch, 2)
        self.search_major = QComboBox()
        self.search_major.addItem("专业课", "1")
        self.search_major.addItem("通选课", "0")
        self.search_major.setCurrentIndex(max(0, self.search_major.findData(str(defaults.get("isMajor") or "1"))))
        search_row.addWidget(self.search_major)
        self.search_page = QSpinBox()
        self.search_page.setRange(1, 999)
        self.search_page.setPrefix("第 ")
        self.search_page.setSuffix(" 页")
        self.search_page.setValue(int(defaults.get("pageNumber") or 0) + 1)
        search_row.addWidget(self.search_page)
        self.online_search_button = button("查询在线课程", "primary")
        self.online_search_button.clicked.connect(self._query_online)
        search_row.addWidget(self.online_search_button)
        search_box.addLayout(search_row)
        code_row = QHBoxLayout()
        code_row.addWidget(label("当前批次码", "Muted"))
        self.search_batch_code = QLineEdit()
        self.search_batch_code.setReadOnly(True)
        self.search_batch_code.setPlaceholderText("选择批次后显示完整批次码")
        self.search_batch_code.setToolTip("可选中并复制完整批次码")
        self.search_batch_code.setText(str(self.search_batch.currentData() or ""))
        self.search_batch.currentIndexChanged.connect(
            lambda: self.search_batch_code.setText(str(self.search_batch.currentData() or ""))
        )
        code_row.addWidget(self.search_batch_code, 1)
        search_box.addLayout(code_row)
        advanced = QHBoxLayout()
        advanced.addWidget(label("校区代码", "Muted"))
        self.search_campus = QLineEdit(str(defaults.get("campus") or ""))
        self.search_campus.setPlaceholderText("不限")
        self.search_campus.setFixedWidth(80)
        advanced.addWidget(self.search_campus)
        advanced.addWidget(label("教学班类型", "Muted"))
        self.search_class_type = QLineEdit(str(defaults.get("teachingClassType") or "QXKC"))
        self.search_class_type.setFixedWidth(100)
        advanced.addWidget(self.search_class_type)
        advanced.addWidget(label("其他筛选条件沿用 query_config.json 中的 filters。", "Muted"))
        advanced.addStretch()
        search_box.addLayout(advanced)
        body.addWidget(search_card)

        notice = label(
            f"最近保存：{file_time(self.snapshot.query_file)}  ·  当前文件 {len(self.snapshot.query_rows)} 条 / 总数 {self.snapshot.query_total} 条；右侧筛选仅作用于本地结果。",
            "Muted", True,
        )
        body.addWidget(notice)

        list_card, list_box = card()
        heading = QHBoxLayout()
        heading.addWidget(label("课程列表", "SectionTitle"))
        heading.addStretch()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("在当前结果中筛选课程、教师或教学班")
        self.search_input.setFixedWidth(340)
        self.search_input.textChanged.connect(self._render_query)
        heading.addWidget(self.search_input)
        list_box.addLayout(heading)
        self.query_table = make_table(["课程 / 教学班", "教师", "学分", "容量", "时间地点", "状态", "操作"], 72)
        self.query_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.query_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        for col, width in {1: 100, 2: 65, 3: 85, 5: 84, 6: 95}.items():
            self.query_table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.query_table.setColumnWidth(col, width)
        list_box.addWidget(self.query_table, 1)
        body.addWidget(list_card, 1)
        self._render_query()
        return page

    def _query_online(self) -> None:
        batch_code = self.search_batch.currentData()
        if not batch_code:
            QMessageBox.warning(self, "缺少选课批次", "请先在准备页登录并获取选课批次。")
            return
        config = read_json(ROOT / "query_config.json", {})
        config = dict(config) if isinstance(config, dict) else {}
        config.update({
            "electiveBatchCode": str(batch_code),
            "isMajor": str(self.search_major.currentData()),
            "campus": self.search_campus.text().strip(),
            "teachingClassType": self.search_class_type.text().strip() or "QXKC",
            "searchName": self.online_keyword.text().strip(),
            "pageNumber": str(self.search_page.value() - 1),
            "pageSize": str(config.get("pageSize") or "10"),
        })
        self.statusBar().showMessage("正在查询在线课程…")
        def done(result: object) -> None:
            self.session_verified = True
            self.refresh()
            self.set_page(1)
            self.statusBar().showMessage(f"在线查询完成：本页 {result['count']} 条，共 {result['total']} 条。", 8000)
        self._start_job(lambda: query_courses(config), done, self.online_search_button)

    def _render_query(self) -> None:
        term = self.search_input.text().strip().lower()
        rows = [row for row in self.snapshot.query_rows if term in " ".join(
            str(row.get(key) or "") for key in ("courseName", "teacherName", "teachingClassID")
        ).lower()]
        table = self.query_table
        table.clearSpans()
        table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            class_id = str(row.get("teachingClassID") or "")
            title = f"{row.get('courseName') or '未命名课程'}\n{class_id}"
            times = row.get("teachingTimeList") or []
            first = times[0] if times and isinstance(times[0], dict) else {}
            schedule = f"周{first.get('dayOfWeek') or '?'}  第{first.get('beginSection') or '?'}-{first.get('endSection') or '?'}节"
            place = str(first.get("teachingPlace") or row.get("campusName") or "地点待定")
            capacity = f"{row.get('numberOfSelected') or '0'} / {row.get('classCapacity') or '?'}"
            full = str(row.get("isFull") or "") == "1"
            conflict = str(row.get("isConflict") or "") == "1"
            status = "时间冲突" if conflict else "已满" if full else "可选"
            for col, value in enumerate((title, row.get("teacherName"), row.get("credit"), capacity, f"{schedule}\n{place}", status)):
                table.setItem(index, col, cell(value, "#BA5963" if col == 5 and (full or conflict) else None))
            add = button("已添加" if class_id in self.snapshot.targets else "+ 加入")
            add.setEnabled(bool(class_id) and class_id not in self.snapshot.targets)
            add.clicked.connect(lambda checked=False, item=row: self._add_from_query(item))
            table.setCellWidget(index, 6, table_action(add))
            table.setRowHeight(index, 72)
        if not rows:
            table.setRowCount(1)
            table.setSpan(0, 0, 1, 7)
            table.setItem(0, 0, cell("当前本地快照没有匹配课程。"))

    def _add_from_query(self, row: dict) -> None:
        class_id = str(row.get("teachingClassID") or "")
        batch_code = str(row.get("electiveBatchCode") or "")
        known_codes = {str(item.get("code") or "") for item in self.snapshot.batches}
        if not class_id or batch_code not in known_codes:
            QMessageBox.warning(self, "无法加入目标", "该课程没有可核对的批次，请在目标页手动添加。")
            return
        updated = {**self.snapshot.targets, class_id: batch_code}
        if self._commit_targets(updated, 1):
            self.statusBar().showMessage("已加入目标课程，并保存到 course_batch.json。", 5000)

    def _metric(self, title: str, value: str, subtitle: str) -> QFrame:
        box, content = card()
        content.addWidget(label(title, "Muted"))
        value_label = label(value, "Metric")
        content.addWidget(value_label)
        if title == "历史响应":
            self.history_metric = value_label
        elif title == "最近响应时间":
            self.latest_metric = value_label
        content.addWidget(label(subtitle, "Muted", True))
        return box

    def _build_run(self) -> QWidget:
        page = QWidget()
        body = QVBoxLayout(page)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(16)
        metrics = QHBoxLayout()
        metrics.setSpacing(14)
        class_ids = {str(event.get("_teachingClassId") or "") for event in self.snapshot.events}
        latest_time = str(self.snapshot.events[-1].get("_timestamp") or "")[-8:] if self.snapshot.events else "—"
        metrics.addWidget(self._metric("目标教学班", str(len(self.snapshot.targets)), "来自 course_batch.json"))
        metrics.addWidget(self._metric("历史响应", str(len(self.snapshot.events)), "仅统计已写入的响应"))
        metrics.addWidget(self._metric("涉及教学班", str(len(class_ids - {""})), "来自历史响应记录"))
        metrics.addWidget(self._metric("最近响应时间", latest_time, "来自本地历史日志"))
        body.addLayout(metrics)

        target_card, target_box = card()
        top = QHBoxLayout()
        top.addWidget(label("目标课程", "SectionTitle"))
        top.addStretch()
        add = button("+ 添加教学班", "primary")
        add.setEnabled(not (self.registration_worker and self.registration_worker.isRunning()))
        add.clicked.connect(self._add_manual)
        top.addWidget(add)
        target_box.addLayout(top)
        self.target_table = make_table(["课程 / 教学班", "选课轮次", "状态 / 响应码", "最近提示", "操作"], 54)
        for col, width in {1: 285, 2: 145, 4: 170}.items():
            self.target_table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.target_table.setColumnWidth(col, width)
        self.target_table.setMaximumHeight(260)
        target_box.addWidget(self.target_table)
        body.addWidget(target_card)
        self._render_targets()

        event_card, event_box = card()
        heading = QHBoxLayout()
        heading.addWidget(label("运行动态", "SectionTitle"))
        heading.addWidget(pill("本地历史 + 本次运行", "blue"))
        heading.addStretch()
        ready_for_run = self._targets_ready()
        initial_status = self.run_status_text if ready_for_run else (
            "请先将目标关联当前选课批次" if self.snapshot.targets else "请先添加教学班和选课批次"
        )
        self.run_state_label = label(initial_status, "Muted")
        heading.addWidget(self.run_state_label)
        heading.addWidget(label("间隔", "Muted"))
        self.interval_spin = QSpinBox()
        self.interval_spin.setRange(1, 30)
        self.interval_spin.setSuffix(" 秒")
        self.interval_spin.setValue(1)
        self.interval_spin.setFixedWidth(88)
        heading.addWidget(self.interval_spin)
        active = bool(self.registration_worker and self.registration_worker.isRunning())
        self.start_run_button = button("开始提交", "primary")
        self.start_run_button.setEnabled(not active and ready_for_run)
        self.start_run_button.clicked.connect(self._start_registration)
        heading.addWidget(self.start_run_button)
        self.pause_run_button = button("继续" if self.run_paused else "暂停")
        self.pause_run_button.setEnabled(active)
        self.pause_run_button.clicked.connect(self._toggle_registration)
        heading.addWidget(self.pause_run_button)
        self.stop_run_button = button("停止")
        self.stop_run_button.setEnabled(active)
        self.stop_run_button.clicked.connect(self._stop_registration)
        heading.addWidget(self.stop_run_button)
        event_box.addLayout(heading)
        event_box.addWidget(label("点击“开始提交”后才会发出真实选课请求；系统将按批次开放时间运行。", "Body", True))
        self.event_table = make_table(["时间", "教学班", "接口提示"], 46)
        self.event_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.event_table.setColumnWidth(0, 165)
        event_box.addWidget(self.event_table, 1)
        body.addWidget(event_card, 1)
        self._render_events(self.snapshot.events)
        return page

    def _render_targets(self) -> None:
        rows = list(self.snapshot.targets.items())
        latest = {str(entry.get("_teachingClassId") or ""): entry for entry in self.snapshot.events}
        table = self.target_table
        table.clearSpans()
        table.setRowCount(len(rows))
        active = bool(self.registration_worker and self.registration_worker.isRunning())
        known = {str(batch.get("code") or "") for batch in self.snapshot.batches}
        for index, (class_id, batch_code) in enumerate(rows):
            event = latest.get(class_id, {})
            table.setItem(index, 0, cell(f"{self.snapshot.course_name(class_id)}\n{class_id}"))
            batch_item = cell(f"{self.snapshot.batch_name(batch_code)}\n{batch_code}")
            batch_font = batch_item.font()
            batch_font.setPointSize(10)
            batch_item.setFont(batch_font)
            batch_item.setToolTip(batch_code)
            table.setItem(index, 1, batch_item)
            status = self.live_target_states.get(class_id) or (
                "批次待更新" if batch_code not in known else str(event.get("code") or "—")
            )
            table.setItem(index, 2, cell(status))
            table.setItem(index, 3, cell(str(event.get("msg") or "暂无历史响应")))
            edit = button("编辑", "subtle")
            edit.setEnabled(not active)
            edit.clicked.connect(lambda checked=False, value=class_id: self._edit_target(value))
            remove = button("移除", "subtle")
            remove.setEnabled(not active)
            remove.clicked.connect(lambda checked=False, value=class_id: self._remove_target(value))
            table.setCellWidget(index, 4, table_action(edit, remove))
            table.setRowHeight(index, 66)
        if not rows:
            table.setRowCount(1)
            table.setSpan(0, 0, 1, 5)
            table.setItem(0, 0, cell("尚未添加目标。可在找课页加入课程，或手动添加教学班。"))

    def _add_manual(self) -> None:
        dialog = TargetDialog(self.snapshot, parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        class_id = dialog.class_id.text().strip()
        if class_id in self.snapshot.targets:
            QMessageBox.information(self, "已经添加", "这个教学班已经在目标列表中。")
            return
        updated = {**self.snapshot.targets, class_id: str(dialog.batch.currentData())}
        self._commit_targets(updated, 2)

    def _edit_target(self, class_id: str) -> None:
        dialog = TargetDialog(self.snapshot, class_id, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        updated = {**self.snapshot.targets, class_id: str(dialog.batch.currentData())}
        self._commit_targets(updated, 2)

    def _remove_target(self, class_id: str) -> None:
        answer = QMessageBox.question(self, "移除目标", f"从目标列表移除教学班 {class_id}？")
        if answer != QMessageBox.StandardButton.Yes:
            return
        updated = dict(self.snapshot.targets)
        updated.pop(class_id, None)
        self._commit_targets(updated, 2)

    def _render_events(self, entries: list[dict]) -> None:
        table = self.event_table
        ordered = list(reversed(entries))
        table.setRowCount(len(ordered))
        for index, event in enumerate(ordered):
            class_id = str(event.get("_teachingClassId") or "")
            timestamp = str(event.get("_timestamp") or "").replace("T", " ")[:19]
            for col, value in enumerate((timestamp, self.snapshot.course_name(class_id), event.get("msg") or "")):
                table.setItem(index, col, cell(value))
            table.setRowHeight(index, 46)

    def _start_registration(self) -> None:
        if self.registration_worker and self.registration_worker.isRunning():
            return
        targets = {
            class_id: {"batch": batch, "details": dict(DEFAULT_TARGET_DETAILS)}
            for class_id, batch in self.snapshot.targets.items()
        }
        if not targets:
            QMessageBox.warning(self, "没有目标", "请先添加教学班。")
            return
        if not self._targets_ready():
            QMessageBox.warning(self, "选课批次待更新", "有目标的批次码不在当前学生资料中，请编辑目标或重新登录刷新批次。")
            return
        worker = RegistrationWorker(targets, self.interval_spin.value(), self)
        self.registration_worker = worker
        self.run_paused = False
        self.run_status_text = "正在验证登录…"
        self.run_state_label.setText(self.run_status_text)
        self.start_run_button.setEnabled(False)
        self.pause_run_button.setEnabled(True)
        self.stop_run_button.setEnabled(True)
        worker.state_changed.connect(self._on_run_state)
        worker.event_ready.connect(self._on_submission_event)
        worker.target_state.connect(self._on_target_state)
        worker.failed.connect(self._on_run_failed)
        worker.completed.connect(self._on_run_completed)
        worker.finished.connect(self._on_run_finished)
        worker.start()
        self._render_targets()

    def _on_run_state(self, status: str) -> None:
        self.run_status_text = status
        self.run_state_label.setText(status)

    def _on_submission_event(self, record: dict) -> None:
        self.snapshot.events.append(record)
        self._render_events(self.snapshot.events)
        self._render_targets()
        self.history_metric.setText(str(len(self.snapshot.events)))
        self.latest_metric.setText(str(record.get("_timestamp") or "")[-8:])

    def _on_target_state(self, class_id: str, status: str) -> None:
        self.live_target_states[class_id] = status
        self._render_targets()

    def _on_run_failed(self, message: str) -> None:
        self.run_status_text = "已停止 · 发生错误"
        self.run_state_label.setText(self.run_status_text)
        self._show_service_error(message)

    def _on_run_completed(self, message: str) -> None:
        self.run_status_text = message
        self.run_state_label.setText(message)
        self.statusBar().showMessage(message, 10000)

    def _on_run_finished(self) -> None:
        if self.registration_worker:
            self.registration_worker.deleteLater()
        self.registration_worker = None
        self.run_paused = False
        self.start_run_button.setEnabled(self._targets_ready())
        self.pause_run_button.setEnabled(False)
        self.stop_run_button.setEnabled(False)
        self._render_targets()

    def _toggle_registration(self) -> None:
        if not self.registration_worker:
            return
        if self.run_paused:
            self.registration_worker.resume()
            self.run_paused = False
            self.pause_run_button.setText("暂停")
        else:
            self.registration_worker.pause()
            self.run_paused = True
            self.pause_run_button.setText("继续")

    def _stop_registration(self) -> None:
        if self.registration_worker:
            self.registration_worker.request_stop()
            self.run_status_text = "停止中…"
            self.run_state_label.setText(self.run_status_text)
            self.stop_run_button.setEnabled(False)

    def _build_schedule(self) -> QWidget:
        page = QWidget()
        body = QVBoxLayout(page)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(16)
        summary, summary_box = card(True)
        row = QHBoxLayout()
        title = QVBoxLayout()
        title.addWidget(label("已选结果与课表", "SectionTitle"))
        title.addWidget(label(
            f"最近保存：{file_time(self.snapshot.selected_file)}  ·  {len(self.snapshot.selected_rows)} 条排课记录  ·  {self.snapshot.selected_batch_count} 个批次",
            "Body", True,
        ))
        row.addLayout(title, 1)
        row.addStretch()
        row.addWidget(pill(f"{self.snapshot.selected_failed_count} 个批次读取失败" if self.snapshot.selected_failed_count else "本地记录已读取", "amber" if self.snapshot.selected_failed_count else "green"), 0, Qt.AlignmentFlag.AlignTop)
        summary_box.addLayout(row)
        body.addWidget(summary)

        tabs = QTabWidget()
        calendar = QWidget()
        calendar_box = QVBoxLayout(calendar)
        controls = QHBoxLayout()
        controls.addWidget(label("教学周", "SectionTitle"))
        self.week_combo = QComboBox()
        self.week_combo.view().setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        active_weeks = [
            len(str(record.get("week") or "").rstrip("0"))
            for record in self.snapshot.selected_rows
            if set(str(record.get("week") or "")) <= {"0", "1"}
        ]
        for week in range(1, min(52, max([18, *active_weeks])) + 1):
            self.week_combo.addItem(f"第 {week} 周", week)
        self.week_combo.currentIndexChanged.connect(self._render_week)
        controls.addWidget(self.week_combo)
        controls.addStretch()
        refresh_selected = button("在线刷新已选")
        refresh_selected.clicked.connect(lambda: self._refresh_selected_online(refresh_selected))
        controls.addWidget(refresh_selected)
        pdf = button("生成整学期 PDF")
        pdf.clicked.connect(lambda: self._generate_export("pdf", pdf))
        controls.addWidget(pdf)
        excel = button("生成逐周 Excel", "primary")
        excel.clicked.connect(lambda: self._generate_export("excel", excel))
        controls.addWidget(excel)
        calendar_box.addLayout(controls)
        calendar_box.addWidget(label("点击课程格可查看完整名称；每门课程显示在其起始节次。", "Muted"))
        self.week_table = make_table(["周一", "周二", "周三", "周四", "周五", "周六", "周日"], 68)
        self.week_table.setRowCount(13)
        self.week_table.setVerticalHeaderLabels([f"{n:02d}" for n in range(1, 14)])
        self.week_table.verticalHeader().show()
        self.week_table.verticalHeader().setDefaultSectionSize(68)
        calendar_box.addWidget(self.week_table, 1)
        tabs.addTab(calendar, "周课表")

        selected = QWidget()
        selected_box = QVBoxLayout(selected)
        self.selected_table = make_table(["课程 / 教学班", "教师", "周次", "时间", "地点"], 54)
        selected_box.addWidget(self.selected_table)
        tabs.addTab(selected, "已选清单")
        body.addWidget(tabs, 1)
        self._render_week()
        self._render_selected()
        return page

    def _render_week(self) -> None:
        table = self.week_table
        for row in range(13):
            for col in range(7):
                table.setItem(row, col, cell(""))
        week = int(self.week_combo.currentData() or 1)
        grouped: dict[tuple[int, int], list[str]] = {}
        for course in self.snapshot.selected_rows:
            if not week_active(course, week):
                continue
            try:
                day = int(course.get("dayOfWeek")) - 1
                section = int(course.get("beginSection")) - 1
            except (TypeError, ValueError):
                continue
            if not (0 <= day < 7 and 0 <= section < 13):
                continue
            name = str(course.get("courseName") or "未命名课程")
            end = course.get("endSection") or "?"
            place = str(course.get("teachingPlace") or "地点待定")
            grouped.setdefault((section, day), []).append(f"{name}\n{section + 1}-{end}节 · {place}")
        for (section, day), descriptions in grouped.items():
            item = cell("\n────\n".join(descriptions), "#234D88")
            item.setToolTip("\n\n".join(descriptions))
            item.setBackground(QColor("#EAF3FF"))
            table.setItem(section, day, item)

    def _render_selected(self) -> None:
        table = self.selected_table
        table.setRowCount(len(self.snapshot.selected_rows))
        for index, course in enumerate(self.snapshot.selected_rows):
            fields = (
                f"{course.get('courseName') or '未命名课程'}\n{course.get('teachingClassID') or ''}",
                course.get("teacherName"),
                course.get("weekName"),
                f"周{course.get('dayOfWeek') or '?'}  第{course.get('beginSection') or '?'}-{course.get('endSection') or '?'}节",
                course.get("teachingPlace") or "地点待定",
            )
            for col, value in enumerate(fields):
                table.setItem(index, col, cell(value))
            table.setRowHeight(index, 58)

    def _refresh_selected_online(self, control: QPushButton) -> None:
        self.statusBar().showMessage("正在按批次查询已选课程…")
        def done(result: object) -> None:
            self.session_verified = True
            self.refresh()
            self.set_page(3)
            failed = len(result["failed"])
            self.statusBar().showMessage(f"已选课程已更新：{result['count']} 条排课记录，{failed} 个批次查询失败。", 10000)
        self._start_job(query_all_selected, done, control)

    def _generate_export(self, kind: str, control: QPushButton) -> None:
        self.statusBar().showMessage("正在生成课表文件…")
        def done(path: Path) -> None:
            self.statusBar().showMessage(f"课表已生成：{path.name}", 8000)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        self._start_job(lambda: export_schedule(kind), done, control)


def main() -> int:
    parser = argparse.ArgumentParser(description="暨大选课助手桌面界面")
    parser.add_argument("--screenshot", type=Path, help="保存当前页面截图并退出")
    parser.add_argument("--page", choices=["ready", "search", "run", "schedule"], default="ready")
    args = parser.parse_args()
    if args.screenshot:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication(sys.argv[:1])
    # Qt's offscreen renderer may not discover installed CJK fonts on Windows.
    # Register the system font explicitly so screenshots match the desktop UI.
    for font_path in ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/NotoSansSC-VF.ttf"):
        if Path(font_path).exists():
            QFontDatabase.addApplicationFont(font_path)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    smooth_filter = SmoothWheelFilter(app)
    app.installEventFilter(smooth_filter)
    window = MainWindow()
    window.set_page({"ready": 0, "search": 1, "run": 2, "schedule": 3}[args.page])
    window.show()
    if args.screenshot:
        def capture() -> None:
            args.screenshot.parent.mkdir(parents=True, exist_ok=True)
            if not window.grab().save(str(args.screenshot)):
                print(f"截图保存失败：{args.screenshot}", file=sys.stderr)
            else:
                print(f"截图已保存：{args.screenshot}")
            app.quit()
        QTimer.singleShot(650, capture)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
