"""Shared registration engine. Qt and terminal code only supply controls and callbacks."""

from __future__ import annotations

import os
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from courses import ROOT, ServiceError, available_sources, batch_by_code, window_state
from jnu_service import (
    SessionExpired,
    batch_is_open,
    connected,
    log_submission,
    operation_status,
    read_config,
    selected_for_batch,
    submit_volunteer,
    write_json,
)


@dataclass(frozen=True)
class Target:
    class_id: str
    batch: str
    source: str = "QXKC"

    @classmethod
    def from_course(cls, row, source):
        if not row.get("teachingClassID") or not row.get("electiveBatchCode"):
            raise ServiceError("该课程缺少教学班或批次码。")
        if str(row.get("hasTest")) == "1":
            raise ServiceError("该课需要另选实验班，请到教务系统网页完成。")
        return cls(str(row["teachingClassID"]), row["electiveBatchCode"], source)

    def validate(self, profile):
        if not self.class_id.isascii() or not self.class_id.isdigit() or not self.batch:
            raise ServiceError("教学班 ID 必须为数字，且批次码不能为空。")
        batch = batch_by_code(profile, self.batch)
        if self.source not in available_sources(batch):
            raise ServiceError(f"教学班 {self.class_id} 对应的课程入口在该轮次不可用。")
        if window_state(batch) == "unknown":
            raise ServiceError(f"教学班 {self.class_id} 的轮次时间缺失或无效。")
        if str(batch.get("needConfirm")) == "1" and str(batch.get("isConfirmed")) != "1":
            raise ServiceError("请先在教务系统阅读并确认该轮次的选课须知。")
        return batch

    def details(self, profile):
        return {"teachingClassType": self.source, "campus": str(profile.get("campus") or "1"), "isMajor": "1"}


def load_targets():
    mapping = read_config("course_batch.json")
    sources = read_config("course_sources.json")
    targets = {}
    for cid, code in mapping.items():
        source = sources.get(cid) or {}
        if not isinstance(source, dict) or not isinstance(source.get("source", ""), str):
            raise ServiceError(f"请检查 course_sources.json 中教学班 {cid} 的课程入口。")
        mode = source.get("source") if source.get("batch") == code else "QXKC"
        targets[cid] = Target(cid, str(code or ""), mode or "QXKC")
    return targets


def save_targets(targets, *, expected=None):
    # Serialize both configuration files with submissions. Keep the legacy ID -> batch mapping.
    with submission_lock():
        if expected is not None and list(expected.items()) != list(load_targets().items()):
            raise ServiceError("目标已被其他窗口修改，请刷新本地数据再编辑。")
        sources = {
            t.class_id: {"source": t.source, "batch": t.batch} for t in targets.values() if t.source != "QXKC"
        }
        previous = read_config("course_sources.json")
        write_json(ROOT / "course_sources.json", sources)
        try:
            write_json(ROOT / "course_batch.json", {cid: t.batch for cid, t in targets.items()})
        except OSError:
            write_json(ROOT / "course_sources.json", previous)
            raise


@contextmanager
def submission_lock():
    """Kernel lock released on exit or crash, including when the lock file remains."""
    with (ROOT / ".registration.lock").open("a+b") as file:
        file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise ServiceError("另一个 CLI 或 GUI 正在提交，请先停止该任务。") from error
        yield


def clear_history():
    with submission_lock():
        (ROOT / "volunteer_response.jsonl").write_text("", encoding="utf-8")


@dataclass(frozen=True)
class Outcome:
    message: str
    verified: bool = False
    retry: bool = False


class Registration:
    def __init__(
        self,
        targets: list[Target],
        interval=1.0,
        *,
        once=False,
        student_code=None,
        from_saved=False,
        state: Callable = print,
        event: Callable = print,
        status: Callable = print,
    ):
        if not targets or (once and len(targets) != 1):
            raise ServiceError("单次提交须指定一个教学班，循环提交须至少有一个目标。")
        self.targets = targets
        self.student_code = student_code
        self.from_saved = from_saved
        self.interval = max(1.0, float(interval))
        self.once = once
        self.state, self.event, self.status = state, event, status
        self.stopped = threading.Event()
        self.running = threading.Event()
        self.running.set()
        self._last_state = ""

    def pause(self):
        self.running.clear()
        self._state("已暂停")

    def resume(self):
        self.running.set()
        self._state("运行中")

    def stop(self):
        self.stopped.set()
        self.running.set()

    def _state(self, message):
        if message != self._last_state and (self.running.is_set() or message == "已暂停"):
            self._last_state = message
            self.state(message)

    def wait(self, seconds=0):
        deadline = time.monotonic() + seconds
        while not self.stopped.is_set():
            if not self.running.wait(0.2):
                continue
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return not self.stopped.is_set()
            self.stopped.wait(min(0.2, remaining))
        return False

    def _verify(self, session, student, target, *, poll):
        cid = target.class_id
        self.status(cid, "待核实")
        failure = ""
        if poll:
            # studentstatus is per account, not per class. Always read the class back.
            for attempt in range(10):
                if not self.wait(1 if attempt else 0):
                    return Outcome("已停止，结果待核实")
                try:
                    result = operation_status(session, student)
                except SessionExpired:
                    raise
                except ServiceError:
                    break
                if str(result.get("code")) == "-1":
                    failure = str(result.get("msg") or "教务系统处理失败")
                    break
                if str(result.get("code")) == "1":
                    break
        for delay in (0, 2, 5):
            if not self.wait(delay):
                return Outcome("已停止，结果待核实")
            try:
                selected = selected_for_batch(session, student, target.batch)
            except SessionExpired:
                raise
            except ServiceError:
                continue
            if any(
                str(row.get("teachingClassID") or row.get("teachingClassId")) == cid
                and (row.get("electiveBatchCode") or target.batch) == target.batch
                for row in selected["dataList"]
            ):
                return Outcome("已选中（已核实）", verified=True)
        if failure:
            return Outcome(f"{failure}，结果待核实，未重复提交")
        return Outcome("结果待核实，请刷新已选课程，未重复提交")

    def _submit(self, session, profile, target, *, early=False):
        cid, student = target.class_id, str(profile["code"])
        try:
            response = submit_volunteer(session, student, cid, target.batch, target.details(profile))
        except SessionExpired as error:
            self.event(log_submission(cid, {
                "_batchCode": target.batch, "_source": target.source,
                "_beforeOpen": early,
                "_localError": True, "code": "", "msg": f"提交时会话失效，结果待核实。{error}",
                "_verification": "待核实",
            }))
            raise
        except ServiceError as error:
            # A timed-out POST may have reached the server.
            response = {"code": "", "msg": str(error), "_localError": True}
        record = {
            **response,
            "_beforeOpen": early,
            "_batchCode": target.batch,
            "_source": target.source,
            "_timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        message = str(response.get("msg") or "")
        code = str(response["code"]) if response.get("code") is not None else ""
        try:
            if code == "1" or "已经存在选课结果" in message or not code:
                record["_verification"] = "待核实"
                outcome = self._verify(session, student, target, poll=code == "1")
                if outcome.verified:
                    record["_verification"] = "已核实选中"
                return outcome
            return Outcome(message or f"教务系统返回 {code}", retry=True)
        finally:
            # Write a single entry even when verification is interrupted or the session expires.
            self.event(log_submission(cid, record))

    def _local_event(self, target, state, reason):
        message = reason if state == "已停止" else f"未提交 · {reason}"
        self.event(log_submission(target.class_id, {
            "_batchCode": target.batch, "_source": target.source,
            "_localState": state, "code": "", "msg": message,
        }))
        self.status(target.class_id, state)

    def run(self) -> Outcome:
        with submission_lock(), connected() as (session, profile):
            if self.student_code and str(profile["code"]) != str(self.student_code):
                raise ServiceError("登录账号已变更，请刷新本地数据并核对目标。")
            if self.from_saved:
                saved = load_targets()
                if (self.once and saved.get(self.targets[0].class_id) != self.targets[0]) or (
                    not self.once and list(saved.values()) != self.targets
                ):
                    raise ServiceError("目标配置已变更，请刷新本地数据并核对目标。")
            rounds = {target: target.validate(profile) for target in self.targets}
            pending = list(self.targets)
            closed_until = {}
            opened = {
                t.batch
                for t, batch in rounds.items()
                if str(batch.get("canSelect")) == "1" and window_state(batch) == "open"
            }
            results = {}
            waiting = {}
            while pending and self.wait():
                sent = False
                for target in list(pending):
                    submitted = False
                    if not self.wait():
                        break
                    phase = window_state(rounds[target])
                    if phase == "future":
                        if target in waiting:
                            continue
                        self._state("开放前提交真实表单")
                        outcome = self._submit(session, profile, target, early=True)
                        submitted = sent = True
                    elif phase == "expired":
                        outcome = Outcome("轮次已结束")
                        self._local_event(target, "已结束", outcome.message)
                        waiting.pop(target, None)
                    elif phase != "open" or time.monotonic() < closed_until.get(target.batch, 0):
                        continue
                    else:
                        if target.batch not in opened:
                            if not batch_is_open(session, target.batch):
                                reason = rounds[target].get("noSelectReason") or "教务系统尚未开放此轮次"
                                if waiting.get(target) != reason:
                                    self._local_event(target, "未开放" if self.once else "等待开放", reason)
                                    waiting[target] = reason
                                if self.once:
                                    return Outcome(reason)
                                closed_until[target.batch] = time.monotonic() + 15
                                continue
                            opened.add(target.batch)
                        # The check above can finish after a pause, stop, or end of the window.
                        if not self.wait() or window_state(rounds[target]) != "open":
                            continue
                        self._state("运行中")
                        waiting.pop(target, None)
                        outcome = self._submit(session, profile, target)
                        submitted = sent = True
                    if submitted:
                        self.status(target.class_id, outcome.message)
                    if self.once:
                        return outcome
                    if outcome.retry:
                        if phase == "future":
                            waiting[target] = outcome.message
                            self.status(target.class_id, "等待开放")
                        elif "开放时间" in outcome.message:
                            opened.discard(target.batch)
                            closed_until[target.batch] = time.monotonic() + 15
                    else:
                        pending.remove(target)
                        results[target] = outcome
                    if pending and submitted and not self.wait(self.interval):
                        break
                if pending and not sent:
                    self._state("等待轮次开放或重试")
                    self.wait(2)
            if self.stopped.is_set():
                for target in waiting:
                    self._local_event(target, "已停止", "等待期间已停止")
                return Outcome("已停止。")
            verified = sum(r.verified for r in results.values())
            if verified == len(self.targets):
                return Outcome("所有目标均已核实选中。", verified=True)
            return Outcome(f"已核实 {verified}/{len(self.targets)}，其余目标请查看状态。")
