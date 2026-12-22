"""CLI for selected and unsuccessful courses."""

import argparse

from cli import configured_batch, run_cli
from courses import LOST_VIEWS
from jnu_service import query_all_selected, query_unsuccessful


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description="刷新全部已选排课，或查看指定轮次的落选记录")
    parser.add_argument("--lost", action="store_true", help="只查落选课程，不确认已读")
    parser.add_argument("--batch", help="落选课程的批次码，默认使用当前轮次")
    parser.add_argument("--view", choices=LOST_VIEWS, help="落选记录范围，默认全部，可选 unread 未读或 read 已读")
    args = parser.parse_args()
    if args.lost:
        result = query_unsuccessful(configured_batch(args.batch), args.view or "all")
        for row in result["rows"]:
            print(
                *(
                    row.get(k) or "—"
                    for k in (
                        "deleteOperateTime",
                        "courseName",
                        "teachingClassID",
                        "teacherName",
                        "deleteOperateTypeName",
                    )
                )
            )
        print(result["batch"]["code"], len(result["rows"]), "条落选记录", result["path"])
        if result["warning"]:
            print(result["warning"])
            return 2
        return
    if args.batch or args.view:
        parser.error("--batch 和 --view 请与 --lost 一起使用，已选课表默认遍历全部轮次。")
    result = query_all_selected()
    print(f"已选 {result['classes']} 个教学班，{result['count']} 条排课记录", result["path"])
    if result["failed"]:
        print("部分轮次查询失败", "、".join(result["failed"]))
        return 2


if __name__ == "__main__":
    run_cli(main)
