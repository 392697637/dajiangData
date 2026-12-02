"""启动 DATAGEO 命令行和运行日志。"""

import sys

from .cli.arguments import build_parser
from .cli.commands import run_command
from .config import PROJECT_ROOT
from .core.logger import run_logger


# 为命令打开按日期命名的日志，命令结束后释放句柄。
def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        with run_logger(PROJECT_ROOT / "logs") as logger:
            return run_command(args, logger)
    except OSError as exc:
        print(f"日志初始化失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
