"""Read-only adapters for the local files used by the desktop preview."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
DEFAULT_TARGET_DETAILS = {"isMajor": "1", "campus": "1", "teachingClassType": "QXKC"}


def _read_json(path: Path, fallback: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def _latest(directory: str, pattern: str) -> Path | None:
    files = list((ROOT / directory).glob(pattern))
    return max(files, key=lambda path: path.stat().st_mtime) if files else None


def short_code(value: Any) -> str:
    code = str(value or "")
    return f"···{code[-6:]}" if len(code) > 6 else code


def week_active(record: dict[str, Any], week: int) -> bool:
    mask = str(record.get("week") or "")
    if mask and set(mask) <= {"0", "1"}:
        return 0 < week <= len(mask) and mask[week - 1] == "1"
    return True


@dataclass
class Snapshot:
    profile: dict[str, Any] = field(default_factory=dict)
    batches: list[dict[str, Any]] = field(default_factory=list)
    targets: dict[str, str] = field(default_factory=dict)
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
        info = _read_json(ROOT / "student_info.json", {})
        profile = info if isinstance(info, dict) else {}
        batches = profile.get("electiveBatchList") or []
        if not isinstance(batches, list):
            batches = []

        mapping = _read_json(ROOT / "course_batch.json", {})
        targets = {
            str(key): str(value)
            for key, value in (mapping.items() if isinstance(mapping, dict) else [])
            if key and value
        }
        query_file = _latest("query_results", "course_query_*.json")
        query = _read_json(query_file, {}) if query_file else {}
        if not isinstance(query, dict) or not isinstance(query.get("dataList"), list):
            query = {}
        query_config = query.get("_guiConfig")
        if not isinstance(query_config, dict):
            query_config = _read_json(ROOT / "query_config.json", {})
        if not isinstance(query_config, dict):
            query_config = {}

        selected_file = _latest("selected_results", "selected_courses_*.json")
        selected = _read_json(selected_file, []) if selected_file else []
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
                        events.append({
                            "_timestamp": item.get("_timestamp", ""),
                            "_teachingClassId": item.get("_teachingClassId", ""),
                            "code": item.get("code", ""),
                            "msg": item.get("msg", ""),
                        })
        except OSError:
            pass

        return cls(
            profile=profile,
            batches=[batch for batch in batches if isinstance(batch, dict)],
            targets=targets,
            query_rows=[row for row in query.get("dataList", []) if isinstance(row, dict)],
            query_config=query_config,
            query_total=int(query.get("totalCount") or 0),
            query_file=query_file,
            selected_rows=selected_rows,
            selected_batch_count=len(selected),
            selected_failed_count=selected_failed_count,
            selected_file=selected_file,
            events=events,
            has_credentials=(ROOT / "cookies.json").exists() and (ROOT / "token.json").exists(),
        )

    def batch_name(self, code: str) -> str:
        for batch in self.batches:
            if batch.get("code") == code:
                return str(batch.get("name") or batch.get("typeName") or "未命名批次")
        return f"未知批次 {short_code(code)}"

    def course_name(self, class_id: str) -> str:
        for row in (*self.query_rows, *self.selected_rows):
            if str(row.get("teachingClassID") or "") == class_id:
                return str(row.get("courseName") or class_id)
        return f"教学班 {class_id}"


def save_targets(targets: dict[str, str]) -> None:
    """Persist a user edit only; loading the GUI never changes course_batch.json."""
    path = ROOT / "course_batch.json"
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(targets, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)
