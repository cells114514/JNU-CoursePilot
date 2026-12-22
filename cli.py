"""Common command-line formatting. Network and scheduling live in jnu_service / registration."""

import sys

from courses import ServiceError, batch_list, batch_summary
from jnu_service import query_defaults


def show_batches(profile):
    batches = batch_list(profile)
    if not batches:
        print("当前没有可用轮次。")
    for batch in batches:
        print(batch.get("name"), batch["code"])
        print(" ", batch_summary(batch), batch.get("beginTime"), "—", batch.get("endTime"))


def configured_batch(explicit):
    return explicit or query_defaults().get("electiveBatchCode")


def run_cli(main):
    try:
        sys.exit(main() or 0)
    except KeyboardInterrupt:
        print("\n已中断。如已发出提交请求，请刷新已选结果。", file=sys.stderr)
        sys.exit(130)
    except (ServiceError, OSError, ValueError) as error:
        print(f"操作未完成。{error}", file=sys.stderr)
        sys.exit(1)
