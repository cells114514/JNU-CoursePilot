"""CLI for online eligibility checks, a single submission, or the target queue."""

import argparse

from cli import run_cli
from courses import SOURCES, ServiceError
from jnu_service import check_course
from local_data import Snapshot
from registration import Registration, load_targets


def main():
    parser = argparse.ArgumentParser(
        allow_abbrev=False, description="无参数时按 course_batch.json 轮询提交，开放前也会真实提交一次，Ctrl+C 停止"
    )
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", metavar="ID", help="只检查选课限制")
    action.add_argument("--once", metavar="ID", help="真实提交这个教学班一次并核实")
    parser.add_argument("--batch", help="批次码，优先于目标或默认查询配置")
    parser.add_argument("--source", choices=SOURCES, help="单次提交入口，默认按目标、最近查询、QXKC 的顺序选择")
    parser.add_argument("--interval", type=int, default=1, help="循环提交间隔，最少 1 秒")
    args = parser.parse_args()
    if args.interval < 1:
        parser.error("--interval 至少 1 秒")
    if args.batch is not None and not args.batch.strip():
        parser.error("批次码不能为空。")
    from_saved = args.once is None
    student_code = None
    if args.check is not None or args.once is not None:
        cid = args.check if args.check is not None else args.once
        if not cid.isascii() or not cid.isdigit():
            parser.error("请输入数字形式的教学班 ID。")
        latest = Snapshot.load()
        if args.check is not None:
            if args.source:
                parser.error("检查不需要课程入口，--source 只用于 --once。")
            batch = latest.resolve_batch(cid, args.batch)
            row = latest.find_course(cid, batch)
            print(cid, check_course(cid, batch, (row or {}).get("conflictDesc")))
            return
        queue = [latest.resolve_target(cid, args.batch, args.source)]
        from_saved = not args.source and latest.targets.get(cid) == queue[0].batch
        student_code = latest.profile.get("code")
    else:
        if args.batch is not None or args.source:
            parser.error("指定批次或入口时请使用 --once ID 或 --check ID。")
        targets = load_targets()
        if not targets:
            raise ServiceError("请先在 course_batch.json 或 GUI 添加教学班和轮次。")
        queue = list(targets.values())

    def on_event(record):
        print(record["_timestamp"], record["_teachingClassId"], record.get("code"), record.get("msg"), flush=True)

    result = Registration(
        queue,
        args.interval,
        once=args.once is not None,
        from_saved=from_saved,
        student_code=student_code,
        event=on_event,
    ).run()
    if args.once is None:
        print(result.message)
    return 0 if result.verified else 2


if __name__ == "__main__":
    run_cli(main)
