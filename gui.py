"""Desktop GUI for the JNU course selection workflow."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPropertyAnimation,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import QColor, QDesktopServices, QFontDatabase
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractScrollArea,
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QScrollBar,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from courses import (
    FILTERS,
    LOST_VIEWS,
    ROOT,
    SOURCES,
    ServiceError,
    available_sources,
    batch_summary,
    capacity,
    course_status,
    course_text,
    search_config,
    search_filters,
    section_count,
    selected_count,
    source_filters,
    time_text,
)
from gui_workers import JobWorker, LoginWorker, RegistrationWorker
from jnu_service import (
    check_course,
    export_schedule,
    load_options,
    query_all_selected,
    query_courses,
    query_profile,
    query_unsuccessful,
    refresh_options,
    switch_batch,
    validate_saved_session,
)
from local_data import Snapshot
from registration import Target, clear_history, save_targets
from schedule import meeting_time, meeting_weeks, plan_schedule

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
QPushButton[kind="subtle"]:disabled { color: #9BA9BA; }
QWidget#TableActions { background: transparent; }
QWidget#TableActions QPushButton { padding: 4px 7px; }
QPlainTextEdit { background: white; border: 1px solid #D9E3EF; border-radius: 9px; padding: 12px; }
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
    item.setTextFormat(Qt.TextFormat.PlainText)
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
    holder.setObjectName("TableActions")
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(4, 4, 4, 4)
    layout.setSpacing(2)
    for control in controls:
        layout.addWidget(control)
        control.setMinimumWidth(52)
        control.setMaximumHeight(34)
    return holder


def card(soft: bool = False) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("SoftCard" if soft else "Card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(20, 18, 20, 18)
    layout.setSpacing(12)
    return frame, layout


class TargetTable(QTableWidget):
    rowMoved = Signal(int, int)

    def __init__(self, rows, columns):
        super().__init__(rows, columns)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.origin = None
        self.marker = QFrame(self.viewport())
        self.marker.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.marker.setStyleSheet("background: #246BCE; border: none;")
        self.marker.hide()
        self.scroll_timer = QTimer(self)
        self.scroll_timer.setInterval(35)
        self.scroll_timer.timeout.connect(self._scroll_drag)

    def mousePressEvent(self, event):
        self._cancel_drag()
        super().mousePressEvent(event)
        pos = event.position().toPoint()
        if (event.button() == Qt.MouseButton.LeftButton and self.dragEnabled()
                and self.rowAt(pos.y()) >= 0 and self.columnAt(pos.x()) != self.columnCount() - 1):
            self.origin = pos
            self.source_row = self.rowAt(pos.y())

    def mouseMoveEvent(self, event):
        if self.origin is None or not event.buttons() & Qt.MouseButton.LeftButton:
            return super().mouseMoveEvent(event)
        pos = event.position().toPoint()
        if not self.scroll_timer.isActive():
            if (pos - self.origin).manhattanLength() < QApplication.startDragDistance():
                return
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            self.scroll_timer.start()
        self.drag_y = pos.y()
        self._show_gap()

    def _scroll_drag(self):
        height = self.viewport().height()
        if self.drag_y < 22 or self.drag_y >= height - 22:
            bar = self.verticalScrollBar()
            bar.setValue(bar.value() + (-12 if self.drag_y < 22 else 12))
            self._show_gap()

    def _show_gap(self):
        view = self.viewport()
        y = max(0, min(self.drag_y, view.height() - 1))
        row = self.rowAt(y)
        if row < 0:
            row = self.rowCount() - 1
        top = self.rowViewportPosition(row)
        below = y >= top + self.rowHeight(row) / 2
        self.gap = row + int(below)
        edge = top + self.rowHeight(row) if below else top
        self.marker.setGeometry(0, max(0, min(edge - 2, view.height() - 3)), view.width(), 3)
        self.marker.show()
        self.marker.raise_()

    def _cancel_drag(self):
        self.origin = None
        self.scroll_timer.stop()
        self.marker.hide()
        self.viewport().unsetCursor()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self._cancel_drag()
        else:
            super().keyPressEvent(event)

    def mouseReleaseEvent(self, event):
        pos = event.position().toPoint()
        move = (self.scroll_timer.isActive() and event.button() == Qt.MouseButton.LeftButton
                and self.viewport().rect().contains(pos))
        if move:
            self.drag_y = pos.y()
            self._show_gap()
            dest = self.gap - int(self.gap > self.source_row)
        self._cancel_drag()
        super().mouseReleaseEvent(event)
        if move and dest != self.source_row:
            self.rowMoved.emit(self.source_row, dest)


def make_table(headers: list[str], row_height: int = 52, *, table_type=QTableWidget) -> QTableWidget:
    table = table_type(0, len(headers))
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
    item = QTableWidgetItem(str(text if text is not None else ""))
    item.setToolTip(item.text())
    if color:
        item.setForeground(QColor(color))
    return item


def file_time(path: Path | None) -> str:
    if not path:
        return "暂无本地记录"
    return datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")


class FilterDialog(QDialog):
    def __init__(self, batch, source, values, parent):
        super().__init__(parent)
        self.setWindowTitle(f"{SOURCES[source][0]} · 高级筛选")
        self.setMinimumWidth(430)
        layout = QFormLayout(self)
        layout.setSpacing(10)
        choices = load_options(batch)
        self.boxes = {}
        for field in source_filters(source):
            combo = QComboBox()
            combo.setEditable(True)
            combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(18)
            combo.addItem("不限", "")
            for name, value in choices[field].items():
                combo.addItem(name, value)
            current = str(values.get(field, ""))
            index = combo.findData(current)
            if index < 0:
                combo.setEditText(current)
            else:
                combo.setCurrentIndex(index)
            self.boxes[field] = combo
            layout.addRow(FILTERS[field], combo)
        layout.addRow(label("可选择选项，也可输入名称或代码。", "Muted"))
        buttons = QDialogButtonBox()
        buttons.addButton("清空", QDialogButtonBox.ButtonRole.ResetRole).clicked.connect(self.clear)
        buttons.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.addButton("应用", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def clear(self):
        for combo in self.boxes.values():
            combo.setCurrentIndex(0)
            combo.setEditText("不限")

    def values(self):
        result = {}
        for key, box in self.boxes.items():
            text = box.currentText().strip()
            index = box.findText(text)
            value = box.itemData(index) if index >= 0 else text
            if value:
                result[key] = value
        return result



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
        else:
            self.batch.setCurrentIndex(max(0, self.batch.findData(snapshot.defaults.get("electiveBatchCode"))))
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
        side.addWidget(label("单次选课和循环提交会发送真实请求", "SidebarNote", True))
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
        header.addWidget(pill("桌面版 · Beta", "blue"))
        refresh = button("刷新本地数据")
        refresh.clicked.connect(self._refresh_local)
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

    def _refresh_local(self):
        if not self._busy():
            self.session_verified = False
            self.run_status_text = "就绪"
            self.refresh()

    def refresh(self) -> None:
        page = self.stack.currentIndex()
        previous = self.snapshot
        scroll = self.query_table.verticalScrollBar().value()
        term = self.search_input.text()
        if not self.registration_worker:
            self.live_target_states.clear()
        self.snapshot = Snapshot.load()
        preserve = (self.snapshot.query_file == previous.query_file
                    and self.snapshot.defaults == previous.defaults
                    and self.snapshot.profile.get("code") == previous.profile.get("code"))
        if preserve:
            self.snapshot.query_rows = previous.query_rows
            self.snapshot.query_config = previous.query_config
            self.snapshot.query_total = previous.query_total
        self._rebuild_pages()
        self.set_page(max(page, 0))
        if preserve:
            self.search_input.setText(term)
            bar = self.query_table.verticalScrollBar()
            bar.blockSignals(True)
            bar.setValue(scroll)
            bar.blockSignals(False)
        self.statusBar().showMessage("已重新读取本地文件。", 4000)

    def _targets_ready(self) -> bool:
        known = {b.get("code"): available_sources(b) for b in self.snapshot.batches}
        return bool(self.snapshot.targets) and all(
            self.snapshot.sources[cid] in known.get(code, []) for cid, code in self.snapshot.targets.items()
        )

    def _busy(self):
        if self._closing or self._jobs or self.login_worker or self.registration_worker:
            self.statusBar().showMessage("请先结束当前任务，再开始其他在线操作。", 5000)
            return True
        return False

    def _start_job(self, task, on_result, control: QPushButton | None = None) -> None:
        if self._busy():
            return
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
        if self._closing:
            return
        if "登录" in message or "会话" in message:
            self.session_verified = False
            self.session_badge.setText("会话待验证")
            self.session_badge.setProperty("tone", "amber")
            self.session_badge.style().polish(self.session_badge)
            self.login_state.setText(message)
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

    def _commit_targets(self, updated: dict[str, str], page: int, added=None) -> bool:
        if self._busy():
            return False
        try:
            existing = self.snapshot.saved_targets()
            targets = {}
            for cid, batch in updated.items():
                targets[cid] = self.snapshot.resolve_target(cid, batch)
            if added:
                targets[added.class_id] = added
            save_targets(targets, expected=existing)
        except ServiceError as error:
            self._show_service_error(str(error))
            return False
        except OSError as error:
            QMessageBox.critical(self, "保存目标失败", f"无法更新 course_batch.json：{error}")
            return False
        self.live_target_states.clear()
        self.run_status_text = "就绪"
        self.refresh()
        self.set_page(page)
        return True

    def _rebuild_pages(self) -> None:
        self.preview_rows, self.conflicts = plan_schedule(self.snapshot.selected_rows, self.snapshot.target_rows)
        self.scheduled_ids = {str(r.get("teachingClassID")) for r in self.preview_rows}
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
        profile = self.snapshot.profile
        hero_title.addWidget(label("选课准备", "PageTitle"))
        identity = " · ".join(str(profile[k]) for k in ("collegeName", "majorName", "campusName") if profile.get(k))
        hero_title.addWidget(label(identity or "登录后查看个人信息和学分。", "Body", True))
        row.addLayout(hero_title, 1)
        row.addWidget(pill("本地资料" if profile else "尚无学生资料", "green" if profile else "amber"),
                      0, Qt.AlignmentFlag.AlignVCenter)
        hero_box.addLayout(row)
        body.addWidget(hero)

        pair = QHBoxLayout()
        pair.setSpacing(18)
        login_card, login = card()
        login.addWidget(label("01  登录资料", "SectionTitle"))
        credential_text = "本地凭据文件已保存" if self.snapshot.has_credentials else "尚未找到本地凭据文件"
        self.session_badge = pill("会话已验证" if self.session_verified else credential_text,
                                  "green" if self.session_verified else "amber")
        login.addWidget(self.session_badge, 0, Qt.AlignmentFlag.AlignLeft)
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
        default_batch = self.snapshot.defaults.get("electiveBatchCode")
        for entry in self.snapshot.batches:
            name = str(entry.get("name") or "未命名批次")
            batch_list.addWidget(label(name, "SectionTitle", True))
            description = f"{batch_summary(entry)}\n{entry.get('beginTime') or '?'} — {entry.get('endTime') or '?'}"
            batch_list.addWidget(label(description, "Muted", True))
            code_label = label(f"批次码 {entry.get('code') or '—'}", "Code", True)
            code_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            batch_list.addWidget(code_label)
            actions = QHBoxLayout()
            code = entry.get("code")
            choose = button("当前轮次" if code == default_batch else "切换并查课")
            choose.setEnabled(bool(code) and code != default_batch)
            choose.clicked.connect(lambda checked=False, value=code, btn=choose: self._switch_round(value, btn))
            actions.addWidget(choose)
            view = button("个人信息与学分", "primary")
            view.clicked.connect(lambda checked=False, value=code, btn=view: self._profile(value, btn))
            actions.addWidget(view)
            actions.addStretch()
            batch_list.addLayout(actions)
            batch_list.addSpacing(12)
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
            check_row.addWidget(pill(f"{title}  {'已就绪' if okay else '暂无'}", "green" if okay else "gray"))
        check_row.addStretch()
        footer_box.addLayout(check_row)
        body.addWidget(footer)
        return page

    def _switch_round(self, code, btn):
        def done(response):
            batch, result = response
            self.session_verified = True
            self.refresh()
            self.set_page(1)
            self.statusBar().showMessage(f"已切换到 {batch.get('name')}。{result['summary']}", 8000)
        self._start_job(lambda: switch_batch(code), done, btn)

    def _profile(self, code, btn):
        def done(message):
            self.session_verified = True
            self.refresh()
            self._view_text("个人信息与学分", message)
        self._start_job(lambda: query_profile(code), done, btn)

    def _view_text(self, title, message):
        if self._closing:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.resize(600, 360 if len(message) < 240 else 600)
        layout = QVBoxLayout(dialog)
        content = QPlainTextEdit()
        content.setReadOnly(True)
        content.setPlainText(message)
        layout.addWidget(content)
        close = button("关闭")
        close.clicked.connect(dialog.accept)
        layout.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)
        dialog.exec()
        dialog.deleteLater()

    def _start_login(self) -> None:
        if self._busy():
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
        defaults = self.snapshot.search_defaults()
        self.filters = search_filters(defaults)
        search_card, search_box = card(True)
        search_row = QHBoxLayout()
        self.search_batch = QComboBox()
        self.search_batch.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.search_batch.setMinimumContentsLength(10)
        for batch in self.snapshot.batches:
            if batch.get("code"):
                self.search_batch.addItem(str(batch.get("name") or "未命名批次"), batch["code"])
        self.search_batch.setCurrentIndex(max(0, self.search_batch.findData(defaults.get("electiveBatchCode"))))
        search_row.addWidget(self.search_batch, 2)
        self.search_source = QComboBox()
        search_row.addWidget(self.search_source)
        self.online_keyword = QLineEdit(str(defaults.get("searchName") or ""))
        self.online_keyword.setPlaceholderText("课程名、教师、课程号或班号")
        self.online_keyword.returnPressed.connect(self._query_online)
        search_row.addWidget(self.online_keyword, 3)
        self.page_size = QSpinBox()
        self.page_size.setRange(1, 200)
        self.page_size.setPrefix("每页 ")
        self.page_size.setSuffix(" 条")
        size = str(defaults.get("pageSize") or 10)
        self.page_size.setValue(int(size) if size.isdecimal() else 10)
        search_row.addWidget(self.page_size)
        self.online_search_button = button("查询课程", "primary")
        self.online_search_button.clicked.connect(self._query_online)
        search_row.addWidget(self.online_search_button)
        search_box.addLayout(search_row)
        code_row = QHBoxLayout()
        code_row.addWidget(label("批次码", "Muted"))
        self.search_batch_code = label("", "Body")
        self.search_batch_code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        code_row.addWidget(self.search_batch_code, 1)
        self.filter_button = button("高级筛选")
        self.filter_button.clicked.connect(self._filter_dialog)
        code_row.addWidget(self.filter_button)
        options = button("更新筛选选项")
        options.clicked.connect(lambda: self._start_job(refresh_options, self._options_ready, options))
        code_row.addWidget(options)
        search_box.addLayout(code_row)
        body.addWidget(search_card)

        list_card, list_box = card()
        heading = QHBoxLayout()
        heading.addWidget(label("课程列表", "SectionTitle"))
        self.query_notice = label("", "Muted", True)
        heading.addWidget(self.query_notice, 1)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("筛选已加载的课程、教师或编号")
        self.search_input.setFixedWidth(240)
        self.search_input.textChanged.connect(self._render_query)
        heading.addWidget(self.search_input)
        list_box.addLayout(heading)
        self.query_table = make_table(["课程 / 教学班", "教师", "学分", "已选 / 容量", "时间地点", "状态", "操作"], 72)
        for col, width in {1: 86, 2: 60, 3: 100, 5: 95, 6: 128}.items():
            self.query_table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.query_table.setColumnWidth(col, width)
        self.query_table.cellDoubleClicked.connect(self._course_detail)
        list_box.addWidget(self.query_table, 1)
        footer = QHBoxLayout()
        footer.addWidget(label("双击查看全部上课安排、考试和课程详情", "Muted", True), 1)
        self.once_button = button("单次选课")
        self.once_button.clicked.connect(self._select_row_once)
        footer.addWidget(self.once_button)
        self.more_button = button("加载更多")
        self.more_button.clicked.connect(self._load_more)
        footer.addWidget(self.more_button)
        list_box.addLayout(footer)
        body.addWidget(list_card, 1)
        self._round_changed(defaults.get("teachingClassType", "QXKC"), reset=False)
        self.search_batch.currentIndexChanged.connect(lambda: self._round_changed(self.search_source.currentData()))
        self.search_source.currentIndexChanged.connect(self._source_changed)
        self.online_keyword.textEdited.connect(lambda: self._source_changed())
        self.page_size.valueChanged.connect(self._render_query)
        self.query_table.verticalScrollBar().valueChanged.connect(self._scroll_query)
        return page

    @staticmethod
    def _page_number(config):
        try:
            return max(1, int(config.get("pageNumber") or 0) + 1)
        except (TypeError, ValueError):
            return 1

    def _round_changed(self, source, reset=True):
        if reset:
            self.filters = {}
            self.online_keyword.clear()
        code = self.search_batch.currentData()
        self.search_batch_code.setText(code or "暂无轮次")
        self.current_batch = next((b for b in self.snapshot.batches if b.get("code") == code), {})
        self.search_source.blockSignals(True)
        self.search_source.clear()
        for key in available_sources(self.current_batch):
            self.search_source.addItem(SOURCES[key][0], key)
        self.search_source.setCurrentIndex(max(0, self.search_source.findData(source)))
        self.search_source.blockSignals(False)
        self._source_changed(reset=reset)

    def _source_changed(self, index=None, *, reset=True):
        source = self.search_source.currentData()
        self.online_search_button.setEnabled(bool(source and self.search_batch.currentData()))
        self.filter_button.setEnabled(bool(source))
        keys = source_filters(source)
        active = [f"{FILTERS[key]} {self.filters[key]}" for key in keys if self.filters.get(key) not in (None, "")]
        self.filter_button.setText(f"高级筛选（{len(active)}）" if active else "高级筛选")
        self.filter_button.setToolTip("\n".join(active) or "未启用筛选")
        self._render_query()

    def _filter_dialog(self):
        dialog = FilterDialog(self.current_batch, self.search_source.currentData(), self.filters, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.filters = dialog.values()
            self._source_changed()
        dialog.deleteLater()

    def _options_ready(self, result):
        self.statusBar().showMessage(f"已更新 {sum(map(len, result.values()))} 个选项，可在高级筛选中选择。", 7000)

    def _scroll_query(self, value):
        bar = self.query_table.verticalScrollBar()
        if value > 0 and value == bar.maximum() and self.more_button.isEnabled():
            self._load_more()

    def _load_more(self):
        if self._busy() or not self.more_button.isEnabled():
            return
        config = self._search_config()
        config["pageNumber"] = str(self._page_number(self.snapshot.query_config))
        table = self.query_table
        self.statusBar().showMessage("正在加载下一页…")

        def done(result):
            if table is not self.query_table or self._search_config() != dict(config, pageNumber="0"):
                self.statusBar().showMessage("筛选条件已变化，请重新查询。", 4000)
                return
            self.snapshot.query_config = config
            self.snapshot.query_file = Path(result["path"])
            self.snapshot.query_total = result["total"]
            seen = {row["teachingClassID"] for row in self.snapshot.query_rows if row["teachingClassID"]}
            for row in result["rows"]:
                cid = row["teachingClassID"]
                if not cid or cid not in seen:
                    self.snapshot.query_rows.append(row)
                    seen.add(cid)
            self._render_query(append=True)
            self.statusBar().showMessage(result["summary"], 5000)

        self._start_job(lambda: query_courses(config), done, self.online_search_button)

    def _query_online(self):
        if self.snapshot.config_error:
            self._show_service_error(self.snapshot.config_error)
            return
        if not self.search_batch.currentData() or not self.search_source.currentData():
            QMessageBox.warning(self, "缺少课程入口", "请先在准备页登录并选择有效轮次。")
            return
        config = self._search_config()
        self.statusBar().showMessage("正在查询课程…")
        def done(result):
            self.session_verified = True
            self.refresh()
            self.statusBar().showMessage(result["summary"], 8000)
        self._start_job(lambda: query_courses(config, remember=True), done, self.online_search_button)

    def _search_config(self):
        defaults = self.snapshot.search_defaults()
        return search_config(defaults, batch=self.search_batch.currentData(), source=self.search_source.currentData(),
                             keyword=self.online_keyword.text(), page=0,
                             size=self.page_size.value(), filters=self.filters)

    def _render_query(self, *args, append=False):
        term = self.search_input.text().strip().lower()
        config = self.snapshot.query_config
        source = self.search_source.currentData()
        code = self.search_batch.currentData()
        current = self._search_config()
        same = (bool(code) and code == config.get("electiveBatchCode")
                and source == (config.get("teachingClassType") or "QXKC")
                and current["searchName"] == (config.get("searchName") or "")
                and search_filters(current) == search_filters(config)
                and str(config.get("pageSize") or 10) == current["pageSize"])
        size = self.page_size.value()
        pages = (self.snapshot.query_total + size - 1) // size
        more = same and self._page_number(config) < pages
        self.more_button.setEnabled(more)
        self.more_button.setText("已到末页" if same and not more else "加载更多")
        rows = [row for row in self.snapshot.query_rows if same and row.get("electiveBatchCode") == code]
        if self.snapshot.config_error:
            self.query_notice.setText(self.snapshot.config_error)
        elif same and self.snapshot.query_file:
            self.query_notice.setText(
                f"已加载 {len(rows)} 行 · 第 {self._page_number(config)} / {max(1, pages)} 页 · 共 {self.snapshot.query_total} 条"
            )
        else:
            self.query_notice.setText("请点击「查询课程」获取当前条件的结果")
        start = len(self.query_rows) if append else 0
        self.query_rows = [row for row in rows if term in " ".join(
            str(row.get(key) or "") for key in ("courseName", "teacherName", "courseNumber", "teachingClassID")
        ).lower()]
        table = self.query_table
        if not start:
            table.clearSpans()
            table.setRowCount(0)
        table.setRowCount(len(self.query_rows))
        for index, row in enumerate(self.query_rows[start:], start):
            cid = row["teachingClassID"]
            title = f"{row.get('courseName') or '未命名课程'}\n{cid or row.get('courseNumber') or '—'}"
            times = row.get("teachingTimeList") or []
            schedule = time_text(times[0]) if times else str(row.get("teachingPlace") or "待安排")
            count, left = capacity(row)
            status = course_status(row)
            for col, value in enumerate((title, row.get("teacherName"), row.get("credit"), count, schedule, status)):
                table.setItem(index, col, cell(value, "#BA5963" if col == 5 and status in ("时间冲突", "已满", "不可选") else None))
            table.item(index, 3).setToolTip(f"剩余名额 {left}")
            table.item(index, 4).setToolTip("\n".join(map(time_text, times)) or schedule)
            check = button("检查", "subtle")
            check.setEnabled(bool(cid))
            check.clicked.connect(lambda checked=False, item=row, btn=check: self._check(item, btn))
            add = button("已加入" if cid in self.snapshot.targets else "加入")
            add.setEnabled(bool(cid) and cid not in self.snapshot.targets and str(row.get("hasTest")) != "1")
            add.clicked.connect(lambda checked=False, item=row: self._add_from_query(item))
            table.setCellWidget(index, 6, table_action(check, add))
            table.setRowHeight(index, 72)
        self.once_button.setEnabled(bool(self.query_rows) and not self.registration_worker)
        if not self.query_rows:
            table.setRowCount(1)
            table.setSpan(0, 0, 1, 7)
            table.setItem(0, 0, cell("暂无匹配课程，请检查筛选条件或点击「查询课程」。"))

    def _course_detail(self, index, column):
        if 0 <= index < len(self.query_rows):
            self._view_text("课程详情", course_text(self.query_rows[index]))

    def _check(self, row, btn):
        cid = row["teachingClassID"]
        self.statusBar().showMessage(f"正在检查教学班 {cid}…")
        def done(message):
            self.statusBar().showMessage("检查完成。", 4000)
            self._view_text(f"选课检查 · {cid}", message)
        self._start_job(lambda: check_course(cid, row["electiveBatchCode"], row.get("conflictDesc")), done, btn)

    def _select_row_once(self):
        index = self.query_table.currentRow()
        if not 0 <= index < len(self.query_rows):
            QMessageBox.information(self, "单次选课", "请先选中一个教学班。")
            return
        row = self.query_rows[index]
        try:
            target = Target.from_course(row, self.search_source.currentData())
        except ServiceError as error:
            QMessageBox.information(self, "无法直接选课", str(error))
            return
        self._submit_once(target, row.get("courseName"))

    def _add_from_query(self, row):
        cid = row["teachingClassID"]
        target = Target.from_course(row, self.search_source.currentData())
        if self._commit_targets({**self.snapshot.targets, cid: target.batch}, 1, target):
            self.statusBar().showMessage("已加入目标课程。", 5000)

    def _metric(self, title: str, value: str, subtitle: str) -> QFrame:
        box, content = card()
        content.setContentsMargins(18, 12, 18, 12)
        content.setSpacing(7)
        content.addWidget(label(title, "Muted"))
        value_label = label(value, "Metric")
        content.addWidget(value_label)
        if title == "运行记录":
            self.history_metric = value_label
        elif title == "涉及教学班":
            self.class_metric = value_label
        elif title == "最近记录时间":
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
        self.latest_events = {str(event["_teachingClassId"]): event for event in self.snapshot.events
                              if event.get("_teachingClassId")}
        latest_time = str(self.snapshot.events[-1].get("_timestamp") or "")[-8:] if self.snapshot.events else "—"
        metrics.addWidget(self._metric("目标教学班", str(len(self.snapshot.targets)), "来自 course_batch.json"))
        self.credits = self.snapshot.target_credits()
        known_credits = [value for value in self.credits.values() if value is not None]
        missing = len(self.credits) - len(known_credits)
        total = format(sum(known_credits), "f") if known_credits else "0" if not missing else "—"
        note = f"有 {missing} 个教学班学分未知" if missing else "按目标教学班合计"
        metrics.addWidget(self._metric("目标总学分" if not missing else "目标已知学分", total, note))
        metrics.addWidget(self._metric("运行记录", str(len(self.snapshot.events)), "含本地状态和提交响应"))
        metrics.addWidget(self._metric("涉及教学班", str(len(self.latest_events)), "来自运行记录"))
        metrics.addWidget(self._metric("最近记录时间", latest_time, "来自本地历史日志"))
        body.addLayout(metrics)

        target_card, target_box = card()
        top = QHBoxLayout()
        top.addWidget(label("目标课程", "SectionTitle"))
        top.addWidget(label("拖动行调整提交顺序", "Muted"))
        top.addStretch()
        self.clear_targets_button = button("清空目标")
        self.clear_targets_button.clicked.connect(self._clear_targets)
        top.addWidget(self.clear_targets_button)
        self.once_target = button("单次选课")
        self.once_target.clicked.connect(self._target_once)
        top.addWidget(self.once_target)
        self.add_target = button("+ 添加教学班", "primary")
        self.add_target.clicked.connect(self._add_manual)
        top.addWidget(self.add_target)
        target_box.addLayout(top)
        self.target_table = make_table(["课程 / 教学班", "学分", "选课轮次", "状态 / 响应码", "最近提示", "操作"], 54, table_type=TargetTable)
        self.target_table.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.target_table.rowMoved.connect(self._move_target)
        for col, width in {1: 58, 2: 260, 3: 126, 5: 174}.items():
            self.target_table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.target_table.setColumnWidth(col, width)
        self.target_table.setMinimumHeight(110)
        self.target_table.setMaximumHeight(260)
        target_box.addWidget(self.target_table)
        body.addWidget(target_card, 1)
        self._render_targets()

        event_card, event_box = card()
        heading = QHBoxLayout()
        heading.addWidget(label("运行动态", "SectionTitle"))
        self.clear_history_button = button("清空记录")
        self.clear_history_button.clicked.connect(self._clear_history)
        self.clear_history_button.setEnabled(bool(self.snapshot.events) and not self.registration_worker)
        heading.addWidget(self.clear_history_button)
        ready_for_run = self._targets_ready()
        initial_status = self.run_status_text if ready_for_run or self.run_status_text != "就绪" else (
            "请先将目标关联当前选课批次" if self.snapshot.targets else "请先添加教学班和选课批次"
        )
        self.run_state_label = label(initial_status, "Muted", True)
        heading.addWidget(self.run_state_label, 1)
        heading.addWidget(label("间隔", "Muted"))
        self.interval_spin = QSpinBox()
        self.interval_spin.setRange(1, 30)
        self.interval_spin.setSuffix(" 秒")
        self.interval_spin.setValue(int(self.registration_worker.task.interval) if self.registration_worker else 1)
        self.interval_spin.setEnabled(not self.registration_worker)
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
        event_box.addWidget(label("开放前也会真实提交。单次选课只提交选中行，开始提交会对每个目标先提交一次。", "Body", True))
        self.event_table = make_table(["时间", "教学班", "运行提示"], 46)
        self.event_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.event_table.setColumnWidth(0, 165)
        event_box.addWidget(self.event_table, 1)
        body.addWidget(event_card, 1)
        self._render_events(self.snapshot.events)
        return page

    def _move_target(self, source: int, dest: int) -> None:
        rows = list(self.snapshot.targets.items())
        cid, batch = rows.pop(source)
        rows.insert(dest, (cid, batch))
        if self._commit_targets(dict(rows), 2) and cid in self.snapshot.targets:
            self.target_table.selectRow(list(self.snapshot.targets).index(cid))
            self.target_table.scrollToItem(self.target_table.currentItem())
            self.statusBar().showMessage("已保存目标课程顺序，运行时将按此顺序提交。", 4000)

    def _render_targets(self) -> None:
        rows = list(self.snapshot.targets.items())
        table = self.target_table
        table.clearSpans()
        table.setRowCount(len(rows))
        active = self.registration_worker is not None
        table.setDragEnabled(len(rows) > 1 and not active and not self.snapshot.target_error)
        self.add_target.setEnabled(not active and not self.snapshot.target_error)
        self.clear_targets_button.setEnabled(not active and bool(rows))
        self.once_target.setEnabled(not active and bool(rows))
        known = {b.get("code"): available_sources(b) for b in self.snapshot.batches}
        for index, (class_id, batch_code) in enumerate(rows):
            event = self.latest_events.get(class_id, {})
            if event.get("_batchCode") and event["_batchCode"] != batch_code:
                event = {}
            course_name = self.snapshot.course_name(class_id)
            title = course_name if course_name == f"教学班 {class_id}" else f"{course_name}\n{class_id}"
            if details := self.conflicts.get(class_id):
                item = cell(f"时间冲突 · {title}", "#BD2639")
                item.setToolTip(title + "\n\n" + "\n\n".join(sorted(details)))
            elif class_id not in self.scheduled_ids:
                item = cell(f"排课未知 · {title}", "#946112")
                item.setToolTip(title + "\n缺少上课时间，无法检查冲突。请在找课页查询该教学班。")
            else:
                item = cell(title)
            table.setItem(index, 0, item)
            source = self.snapshot.sources[class_id]
            name = SOURCES[source][0] if source in SOURCES else "未知入口"
            batch_item = cell(f"{self.snapshot.batch_name(batch_code)} · {name}\n{batch_code}")
            batch_font = batch_item.font()
            batch_font.setPointSize(10)
            batch_item.setFont(batch_font)
            batch_item.setToolTip(batch_item.text())
            credit = self.credits[class_id]
            credit_item = cell(format(credit, "f") if credit is not None else "—")
            credit_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            table.setItem(index, 1, credit_item)
            table.setItem(index, 2, batch_item)
            status = self.live_target_states.get(class_id) or (
                "批次待更新" if source not in known.get(batch_code, []) else str(event.get("_localState") or event.get("_verification") or event.get("code") or "—")
            )
            table.setItem(index, 3, cell(status))
            table.setItem(index, 4, cell(str(event.get("msg") or "暂无历史记录")))
            # Reuse the controls while status updates arrive, preserving focus and geometry.
            actions = table.cellWidget(index, 5)
            if actions:
                actions.setEnabled(not active)
                continue
            edit = button("编辑", "subtle")
            edit.clicked.connect(lambda checked=False, value=class_id: self._edit_target(value))
            remove = button("移除", "subtle")
            remove.clicked.connect(lambda checked=False, value=class_id: self._remove_target(value))
            check = button("检查", "subtle")
            check.setEnabled(batch_code in known)
            item = {"teachingClassID": class_id, "electiveBatchCode": batch_code}
            check.clicked.connect(lambda checked=False, value=item, btn=check: self._check(value, btn))
            actions = table_action(check, edit, remove)
            actions.setEnabled(not active)
            table.setCellWidget(index, 5, actions)
            table.setRowHeight(index, 66)
        if not rows:
            table.setRowCount(1)
            table.setSpan(0, 0, 1, table.columnCount())
            table.setItem(0, 0, cell(self.snapshot.target_error or "尚未添加目标。可在找课页加入课程，或手动添加教学班。"))

    def _clear_targets(self):
        if self._busy():
            return
        if QMessageBox.question(self, "清空目标",
                f"移除全部 {len(self.snapshot.targets)} 个本地目标？已选课程和运行记录会保留。",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self._commit_targets({}, 2)

    def _clear_history(self):
        if self._busy():
            return
        if QMessageBox.question(self, "清空记录",
                "永久清空 CLI 和 GUI 共用的 volunteer_response.jsonl？目标和已选课程会保留。",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        try:
            clear_history()
        except (ServiceError, OSError) as error:
            self._show_service_error(str(error))
            return
        self.run_status_text = "就绪"
        self.refresh()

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
        self.event_table.setRowCount(len(entries))
        for index, event in enumerate(reversed(entries)):
            self._write_event(index, event)

    def _write_event(self, index, event):
        class_id = str(event.get("_teachingClassId") or "")
        timestamp = str(event.get("_timestamp") or "").replace("T", " ")[:19]
        message = " · ".join(str(v) for v in (event.get("msg"), event.get("_verification")) if v)
        for col, value in enumerate((timestamp, self.snapshot.course_name(class_id), message)):
            self.event_table.setItem(index, col, cell(value))
        self.event_table.setRowHeight(index, 46)

    def _target_once(self):
        index = self.target_table.currentRow()
        if not 0 <= index < len(self.snapshot.targets):
            QMessageBox.information(self, "单次选课", "请先选中一个目标教学班。")
            return
        cid = list(self.snapshot.targets)[index]
        self._submit_once(self.snapshot.resolve_target(cid), self.snapshot.course_name(cid), from_saved=True)

    def _submit_once(self, target, name, *, from_saved=False):
        if self._busy():
            return
        text = f"{name or '教学班'}  {target.class_id}\n{self.snapshot.batch_name(target.batch)}\n{target.batch}\n\n开放前也会发送真实表单，系统可能受理。确认提交一次？"
        if QMessageBox.question(self, "单次选课", text, QMessageBox.StandardButton.Yes |
                                QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self.set_page(2)
            self._run_targets([target], once=True, from_saved=from_saved)

    def _start_registration(self) -> None:
        if not self.snapshot.targets:
            QMessageBox.warning(self, "没有目标", "请先添加教学班。")
            return
        if not self._targets_ready():
            QMessageBox.warning(self, "选课批次待更新", "有目标的批次码不在当前学生资料中，请编辑目标或重新登录刷新批次。")
            return
        self._run_targets(list(self.snapshot.saved_targets().values()), from_saved=True)

    def _run_targets(self, targets, *, once=False, from_saved=False):
        if self._busy():
            return
        worker = RegistrationWorker(targets, self.interval_spin.value(), self, once=once,
                                    student_code=self.snapshot.profile.get("code"), from_saved=from_saved)
        self.live_target_states.clear()
        self.registration_worker = worker
        self.clear_history_button.setEnabled(False)
        self.once_button.setEnabled(False)
        self.interval_spin.setEnabled(False)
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
        self.latest_events[record["_teachingClassId"]] = record
        self.event_table.insertRow(0)
        self._write_event(0, record)
        self._render_targets()
        self.class_metric.setText(str(len(self.latest_events)))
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
        self.clear_history_button.setEnabled(bool(self.snapshot.events))
        self.run_paused = False
        self.interval_spin.setEnabled(True)
        self.once_button.setEnabled(bool(self.query_rows))
        self.pause_run_button.setText("暂停")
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
        count = selected_count(self.snapshot.selected_rows)
        title.addWidget(label(f"已选 {count} 个教学班", "SectionTitle"))
        title.addWidget(label(
            f"最近保存：{file_time(self.snapshot.selected_file)}  ·  {len(self.snapshot.selected_rows)} 条排课记录  ·  {self.snapshot.selected_batch_count} 个批次",
            "Body", True,
        ))
        row.addLayout(title, 1)
        row.addWidget(pill(f"{self.snapshot.selected_failed_count} 个批次读取失败" if self.snapshot.selected_failed_count else "本地记录已读取", "amber" if self.snapshot.selected_failed_count else "green"), 0, Qt.AlignmentFlag.AlignTop)
        summary_box.addLayout(row)
        body.addWidget(summary)

        tabs = self.schedule_tabs = QTabWidget()
        calendar = QWidget()
        calendar_box = QVBoxLayout(calendar)
        controls = QHBoxLayout()
        controls.addWidget(label("教学周", "SectionTitle"))
        self.week_combo = QComboBox()
        self.week_combo.view().setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        last_week = max((max(meeting_weeks(r), default=0) for r in self.preview_rows), default=0)
        for week in range(1, max(18, last_week) + 1):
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
        calendar_box.addWidget(label("蓝色为已选，绿色为未选目标。悬停查看详情，导出仅含已选课程。", "Muted"))
        self.week_table = make_table(["周一", "周二", "周三", "周四", "周五", "周六", "周日"], 68)
        sections = max([13] + [section_count(b) for b in self.snapshot.batches] +
                       [time[2] for r in self.preview_rows if (time := meeting_time(r))])
        self.week_table.setRowCount(sections)
        self.week_table.setVerticalHeaderLabels([f"{n:02d}" for n in range(1, sections + 1)])
        self.week_table.verticalHeader().show()
        self.week_table.verticalHeader().setDefaultSectionSize(68)
        calendar_box.addWidget(self.week_table, 1)
        tabs.addTab(calendar, "周课表")

        selected = QWidget()
        selected_box = QVBoxLayout(selected)
        self.selected_table = make_table(["课程 / 教学班", "教师", "周次", "时间", "地点"], 54)
        selected_box.addWidget(self.selected_table)
        tabs.addTab(selected, "已选清单")
        lost = QWidget()
        lost_box = QVBoxLayout(lost)
        choices = QHBoxLayout()
        self.lost_batch = QComboBox()
        for b in self.snapshot.batches:
            self.lost_batch.addItem(f"{b.get('name')} · {b.get('code')}", b.get("code"))
        default = self.snapshot.defaults.get("electiveBatchCode")
        self.lost_batch.setCurrentIndex(max(0, self.lost_batch.findData(default)))
        choices.addWidget(self.lost_batch, 1)
        self.lost_view = QComboBox()
        for value, name in LOST_VIEWS.items():
            self.lost_view.addItem(name, value)
        self.lost_view.setCurrentIndex(max(0, self.lost_view.findData(self.snapshot.lost.get("_view"))))
        choices.addWidget(self.lost_view)
        reload_lost = button("查询落选课程", "primary")
        reload_lost.clicked.connect(lambda: self._refresh_lost(reload_lost))
        reload_lost.setEnabled(bool(self.lost_batch.currentData()))
        choices.addWidget(reload_lost)
        lost_box.addLayout(choices)
        self.lost_note = label("", "Muted", True)
        lost_box.addWidget(self.lost_note)
        self.lost_table = make_table(["时间", "课程 / 教学班", "教师", "落选原因"])
        lost_box.addWidget(self.lost_table)
        self.lost_batch.currentIndexChanged.connect(self._render_lost)
        self.lost_view.currentIndexChanged.connect(self._render_lost)
        self._render_lost()
        tabs.addTab(lost, "落选课程")
        body.addWidget(tabs, 1)
        self._render_week()
        self._render_selected()
        return page

    def _render_week(self) -> None:
        table = self.week_table
        table.clearSpans()
        table.clearContents()
        table.verticalHeader().setDefaultSectionSize(76)
        for row in range(table.rowCount()):
            table.setRowHeight(row, 76)
            for col in range(7):
                table.setItem(row, col, cell(""))
        week = int(self.week_combo.currentData() or 1)
        grouped: dict[tuple[int, int], list[tuple[int, int, str, bool]]] = {}
        for course in self.preview_rows:
            time = meeting_time(course)
            if not time or week not in meeting_weeks(course):
                continue
            day, start, stop = time
            day -= 1
            section = start - 1
            name = str(course.get("courseName") or "未命名课程")
            teacher = str(course.get("teacherName") or "教师待定")
            place = str(course.get("teachingPlace") or "地点待定")
            description = f"{name}\n{teacher}\n{place}"
            for period in range(section, stop):
                grouped.setdefault((period, day), []).append((section, stop, description, bool(course.get("_pending"))))
        for (section, day), meetings in sorted(grouped.items()):
            if grouped.get((section - 1, day)) == meetings:
                continue
            stop = section + 1
            while grouped.get((stop, day)) == meetings:
                stop += 1
            if stop > section + 1:
                table.setSpan(section, day, stop - section, 1)
            descriptions = []
            for start, end, text, pending in meetings:
                state = "未选目标" if pending else "已选"
                descriptions.append(f"{state} · {text}\n第 {start + 1}–{end} 节")
            tooltip = "\n\n".join(descriptions)
            if len(meetings) == 1:
                _, _, text, pending = meetings[0]
                item = cell(text, "#14643E" if pending else "#234D88")
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setToolTip(tooltip)
                item.setBackground(QColor("#DDF7E8" if pending else "#EAF3FF"))
                table.setItem(section, day, item)
                continue

            # Keep both colors visible even for a single overlapping period.
            stack = QWidget()
            layout = QVBoxLayout(stack)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(1)
            for _, _, text, pending in meetings:
                entry = QLabel(text.splitlines()[0])
                entry.setTextFormat(Qt.TextFormat.PlainText)
                entry.setAlignment(Qt.AlignmentFlag.AlignCenter)
                entry.setMinimumWidth(0)
                entry.setStyleSheet("background: #DDF7E8; color: #14643E" if pending
                                    else "background: #EAF3FF; color: #234D88")
                layout.addWidget(entry)
            stack.setToolTip(tooltip)
            table.setRowHeight(section, max(table.rowHeight(section), 32 * len(meetings)))
            table.setCellWidget(section, day, stack)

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

    def _render_lost(self):
        result = self.snapshot.lost
        current = (result.get("_batchCode") == self.lost_batch.currentData()
                   and result.get("_view") == self.lost_view.currentData())
        rows = result.get("dataList") if current else []
        rows = [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
        self.lost_note.setText(
            f"{file_time(self.snapshot.lost_file)} · {len(rows)} 条落选记录 · 查询不会确认已读"
            if current else "请选择轮次和范围后查询。此操作不会将落选提醒标为已读。"
        )
        self.lost_table.setRowCount(len(rows))
        if current and result.get("_warning"):
            self.lost_note.setText(str(result["_warning"]))
        for i, row in enumerate(rows):
            title = f"{row.get('courseName') or '—'}\n{row.get('teachingClassID') or ''}"
            for col, value in enumerate((row.get("deleteOperateTime"), title, row.get("teacherName"), row.get("deleteOperateTypeName"))):
                self.lost_table.setItem(i, col, cell(value))
            self.lost_table.setRowHeight(i, 62)

    def _refresh_lost(self, btn):
        code = self.lost_batch.currentData()
        view = self.lost_view.currentData()
        def done(result):
            self.session_verified = True
            self.refresh()
            self.schedule_tabs.setCurrentIndex(2)
            self.lost_batch.setCurrentIndex(self.lost_batch.findData(code))
            self._render_lost()
        self._start_job(lambda: query_unsuccessful(code, view), done, btn)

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
