"""CLI for course search and round selection."""

import argparse

from cli import run_cli, show_batches
from courses import (
    FILTERS,
    ROOT,
    SOURCES,
    ServiceError,
    batch_by_code,
    capacity,
    course_status,
    course_text,
    search_config,
    search_filters,
    source_filters,
)
from jnu_service import (
    load_options,
    query_courses,
    query_defaults,
    query_profile,
    read_json,
    refresh_options,
    switch_batch,
    validate_saved_session,
)


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description="查询课程、轮次和学分")
    parser.add_argument("keyword", nargs="?", help="课程名、教师、课程编号或班号")
    parser.add_argument("--page", type=int, help="页码，从 0 开始")
    parser.add_argument("--size", type=int, help="每页记录数")
    parser.add_argument("--batch", help="本次查询的批次码")
    parser.add_argument("--source", choices=SOURCES, help=" / ".join(f"{k} {v[0]}" for k, v in SOURCES.items()))
    parser.add_argument(
        "--filter", action="append", default=[], metavar="KEY=VALUE", help="可重复使用，支持中文名称和代码"
    )
    parser.add_argument("--clear", action="store_true", help="本次查询忽略原有筛选条件和关键词")
    parser.add_argument("--save", action="store_true", help="将本次查询条件保存为默认配置")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--batches", action="store_true", help="在线刷新并列出轮次")
    action.add_argument("--switch", metavar="CODE", help="切换默认批次，清空筛选并刷新课程首页")
    action.add_argument("--profile", action="store_true", help="学生资料、学分及在线人数")
    action.add_argument("--options", action="store_true", help="刷新并打印筛选字典")
    action.add_argument("--detail", metavar="ID", help="查看最近一次本地查询中的教学班详情")
    action.add_argument("--add", metavar="ID", help="从最近一次查询加入目标，不提交选课")
    args = parser.parse_args()
    if args.batches:
        show_batches(validate_saved_session())
        return
    if args.switch:
        batch, result = switch_batch(args.switch)
        print("已切换默认轮次", batch.get("name"), batch["code"])
        show_courses(result)
        return
    if args.detail is not None or args.add is not None:
        from local_data import Snapshot
        from registration import save_targets

        snapshot = Snapshot.load()
        if args.detail is not None:
            row = snapshot.find_course(args.detail, args.batch)
            if not row:
                raise ServiceError("最近一次查询中没有这个班号。")
            print(course_text(row))
            return
        target = snapshot.query_target(args.add, args.batch)
        existing = snapshot.saved_targets()
        if target.class_id in existing:
            raise ServiceError("该教学班已在目标中，未覆盖原配置。")
        save_targets({**existing, target.class_id: target}, expected=existing)
        print("已加入目标", target.class_id, target.batch, SOURCES[target.source][0])
        return
    defaults = query_defaults()
    batch = args.batch or defaults.get("electiveBatchCode")
    source = args.source or defaults.get("teachingClassType") or "QXKC"
    if args.profile:
        print(query_profile(batch))
        return
    if args.options:
        refresh_options()
        selected = batch_by_code(read_json(ROOT / "student_info.json"), args.batch) if args.batch else {}
        for key, mapping in load_options(selected).items():
            if not args.source or key in source_filters(source):
                print(key, FILTERS[key], "  ".join(f"{name}={code}" for name, code in mapping.items()))
        return
    reset = (
        args.source
        or args.batch
        or args.clear
        or args.filter
        or args.keyword is not None
        or args.size is not None
    )
    filters = {} if args.clear else search_filters(defaults)
    for item in args.filter:
        key, sep, value = item.partition("=")
        if not sep or key not in source_filters(source):
            parser.error(f"无效筛选项 {item}。请通过 --options 查看可用键。")
        filters[key] = value
    config = search_config(
        defaults,
        batch=batch,
        source=source,
        filters=filters,
        keyword=args.keyword if args.keyword is not None else ("" if args.clear else defaults.get("searchName")),
        page=args.page if args.page is not None else (0 if reset else defaults.get("pageNumber", 0)),
        size=args.size if args.size is not None else defaults.get("pageSize", 10),
    )
    result = query_courses(config, remember=args.save)
    show_courses(result)


def show_courses(result):
    for row in result["rows"]:
        print(
            row.get("courseName"),
            row.get("courseNumber") or "",
            row.get("teachingClassID"),
            row.get("teacherName") or "",
            capacity(row)[0],
            course_status(row),
        )
    print(result["summary"], result["path"])


if __name__ == "__main__":
    run_cli(main)
