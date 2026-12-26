"""Local snapshots shared by the CLI and desktop."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from courses import ROOT, ServiceError, batch_list, flatten_courses, unique_slots
from jnu_service import query_defaults, read_json
from registration import Target, load_targets
from schedule import latest_input_file


def _latest(directory: str, pattern: str) -> Path | None:
    files = list((ROOT / directory).glob(pattern))
    return max(files, key=lambda path: path.stat().st_mtime) if files else None


def target_courses(targets):
    matches = {}
    paths = (ROOT / "query_results").glob("course_query_*.json")
    for path in sorted(paths, key=lambda p: p.stat().st_mtime_ns, reverse=True):
        if len(matches) == len(targets):
            break
        data = read_json(path, {})
        if isinstance(data, list):
            data = {"dataList": data}
        if not isinstance(data, dict) or not isinstance(data.get("dataList"), list):
            continue
        config = data.get("_queryConfig") or data.get("_guiConfig") or {}
        batch = config.get("electiveBatchCode") if isinstance(config, dict) else None
        try:
            rows = flatten_courses([r for r in data["dataList"] if isinstance(r, dict)], batch)
        except (TypeError, ServiceError):
            continue
        for row in rows:
            cid = row["teachingClassID"]
            if cid in targets and row["electiveBatchCode"] == targets[cid]:
                matches.setdefault(cid, row)
    return matches


@dataclass
class Snapshot:
    profile: dict[str, Any] = field(default_factory=dict)
    batches: list[dict[str, Any]] = field(default_factory=list)
    targets: dict[str, str] = field(default_factory=dict)
    target_rows: dict[str, dict] = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)
    target_error: str = ""
    defaults: dict[str, Any] = field(default_factory=dict)
    config_error: str = ""
    lost_file: Path | None = None
    lost: dict[str, Any] = field(default_factory=dict)
    query_rows: list[dict[str, Any]] = field(default_factory=list)
    query_config: dict[str, Any] = field(default_factory=dict)
    query_total: int = 0
    query_file: Path | None = None
    selected_rows: list[dict[str, Any]] = field(default_factory=list)
    selected_batch_count: int = 0
    selected_failed_count: int = 0
    selected_file: Path | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
    has_credentials: bool = False

    @classmethod
    def load(cls) -> "Snapshot":
        info = read_json(ROOT / "student_info.json", {})
        profile = info if isinstance(info, dict) else {}
        batches = batch_list(profile)
        target_error = config_error = ""
        try:
            mapping = load_targets()
        except ServiceError as error:
            mapping = {}
            target_error = str(error)
        try:
            defaults = query_defaults()
        except ServiceError as error:
            defaults = {}
            config_error = str(error)
        targets = {cid: item.batch for cid, item in mapping.items()}
        lost_file = _latest("selected_results", "unsuccessful_*.json")
        lost = read_json(lost_file, {}) if lost_file else {}
        query_file = _latest("query_results", "course_query_*.json")
        query = read_json(query_file, {}) if query_file else {}
        if isinstance(query, list):
            # Early CLI versions saved a bare list of teaching classes.
            query = {"dataList": query, "totalCount": len(query)}
        if not isinstance(query, dict) or not isinstance(query.get("dataList"), list):
            query = {}
        query_config = query.get("_queryConfig", query.get("_guiConfig"))
        if not isinstance(query_config, dict) or not isinstance(query_config.get("filters", {}), dict):
            query_config = {}
        try:
            query_rows = flatten_courses(
                [r for r in query.get("dataList", []) if isinstance(r, dict)],
                query_config.get("electiveBatchCode", ""),
            )
            query_total = int(query.get("totalCount") or len(query_rows))
        except (ValueError, TypeError, ServiceError):
            query_total, query_rows, query_file = 0, [], None
        if not query_config and query_rows:
            query_config = {
                "electiveBatchCode": query_rows[0].get("electiveBatchCode"),
                "teachingClassType": "QXKC",
            }

        try:
            selected_file = latest_input_file()
        except FileNotFoundError:
            selected_file = None
        selected = read_json(selected_file, []) if selected_file else []
        if not isinstance(selected, list):
            selected = []
        selected_rows = []
        selected_failed_count = 0
        for result in selected:
            if not isinstance(result, dict):
                selected_failed_count += 1
                continue
            rows = result.get("dataList")
            if isinstance(rows, list):
                selected_rows.extend(row for row in rows if isinstance(row, dict))
            else:
                selected_failed_count += 1

        events = []
        try:
            with (ROOT / "volunteer_response.jsonl").open(encoding="utf-8") as stream:
                for line in stream:
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(item, dict):
                        events.append(
                            {
                                "_timestamp": item.get("_timestamp", ""),
                                "_teachingClassId": item.get("_teachingClassId", ""),
                                "_batchCode": item.get("_batchCode"),
                                "_verification": item.get("_verification", ""),
                                "_localState": item.get("_localState", ""),
                                "code": item.get("code", ""),
                                "msg": item.get("msg", ""),
                            }
                        )
        except OSError:
            pass

        return cls(
            profile=profile,
            batches=batches,
            targets=targets,
            target_rows=target_courses(targets),
            target_error=target_error,
            defaults=defaults,
            config_error=config_error,
            sources={cid: target.source for cid, target in mapping.items()},
            lost=lost if isinstance(lost, dict) else {},
            lost_file=lost_file,
            query_rows=query_rows,
            query_config=query_config,
            query_total=query_total,
            query_file=query_file,
            selected_rows=unique_slots(selected_rows),
            selected_batch_count=len(selected),
            selected_failed_count=selected_failed_count,
            selected_file=selected_file,
            events=events,
            has_credentials=(ROOT / "cookies.json").exists() and (ROOT / "token.json").exists(),
        )

    def search_defaults(self):
        # A one-off CLI query can be newer than the persisted defaults.
        config = ROOT / "query_config.json"
        if (
            self.query_file
            and self.query_config
            and (not config.exists() or self.query_file.stat().st_mtime_ns > config.stat().st_mtime_ns)
        ):
            return self.query_config
        return self.defaults

    def saved_targets(self):
        if self.target_error:
            raise ServiceError(self.target_error)
        return {cid: Target(cid, code, self.sources[cid]) for cid, code in self.targets.items()}

    def find_course(self, class_id, batch=None):
        return next(
            (
                row
                for row in self.query_rows
                if row["teachingClassID"] == class_id and (not batch or row["electiveBatchCode"] == batch)
            ),
            None,
        )

    def query_target(self, class_id, batch=None):
        row = self.find_course(class_id, batch)
        if row is None:
            raise ServiceError("最近一次查询没有此教学班或轮次不匹配，请重新查课。")
        return Target.from_course(row, self.query_config.get("teachingClassType") or "QXKC")

    def resolve_batch(self, class_id, batch=None):
        if batch:
            return batch
        if self.target_error:
            raise ServiceError(self.target_error)
        if class_id in self.targets:
            return self.targets[class_id]
        row = self.find_course(class_id)
        if row and row.get("electiveBatchCode"):
            return row["electiveBatchCode"]
        if self.config_error:
            raise ServiceError(self.config_error)
        return self.defaults.get("electiveBatchCode") or ""

    def resolve_target(self, class_id, batch=None, source=None):
        """Prefer explicit arguments, then a saved target, then a matching query result."""
        batch = self.resolve_batch(class_id, batch)
        if self.targets.get(class_id) == batch:
            return Target(class_id, batch, source or self.sources[class_id])
        if self.find_course(class_id, batch):
            found = self.query_target(class_id, batch)
            return Target(class_id, found.batch, source or found.source)
        return Target(class_id, batch, source or "QXKC")

    def batch_name(self, code: str) -> str:
        for batch in self.batches:
            if batch.get("code") == code:
                return str(batch.get("name") or batch.get("typeName") or "未命名批次")
        return "未知批次"

    def target_credits(self) -> dict[str, Decimal | None]:
        credits = {}
        for cid in self.targets:
            raw = self.target_rows.get(cid, {}).get("credit")
            try:
                value = Decimal(str(raw))
            except InvalidOperation:
                value = None
            credits[cid] = value if value is not None and value.is_finite() and value >= 0 else None
        return credits

    def course_name(self, class_id: str) -> str:
        if name := self.target_rows.get(class_id, {}).get("courseName"):
            return str(name)
        for row in (*self.query_rows, *self.selected_rows):
            if class_id in self.targets and row.get("electiveBatchCode") not in (None, "", self.targets[class_id]):
                continue
            if str(row.get("teachingClassID") or "") == class_id:
                return str(row.get("courseName") or class_id)
        return f"教学班 {class_id}"
