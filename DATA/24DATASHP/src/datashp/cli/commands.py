"""执行转换与配置查看命令。"""

import json

from ..config import load_settings
from ..core.workflow import convert_directory, convert_file


_COMMAND_ERRORS = (OSError, ValueError, RuntimeError, ImportError, KeyError, json.JSONDecodeError)


# 把一次运行的摘要格式化为终端输出。
def _format_summary(summary):
    lines = [f"源文件：{summary['source']}", f"成果目录：{summary['run']}"]
    for category, info in summary["layers"].items():
        fields = ", ".join(item["name"] for item in info["fields"]) or "（无属性）"
        lines.append(f"  {category}: {info['features']} 条 -> {info['file']}  字段 [{fields}]")
    return "\n".join(lines)


def run_command(args, logger):
    try:
        logger.info("开始执行 %s", args.command)
        settings = load_settings(crs=getattr(args, "crs", None), encoding=getattr(args, "encoding", None))

        if args.command == "settings":
            print(f"输出目录：{settings.output_dir}")
            print(f"属性编码：{settings.encoding}")
            print(f"坐标系声明：{settings.crs}")
            return 0

        output_dir = (args.output or settings.output_dir).resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        source = args.input.resolve()
        wanted = set(args.layer or [])

        if source.is_dir():
            results = convert_directory(source, output_dir, settings, wanted or None)
        else:
            results = [convert_file(source, output_dir, settings, wanted or None)]

        for summary in results:
            logger.info("转换完成 %s -> %s", summary["source"], summary["run"])
        print("\n\n".join(_format_summary(item) for item in results))
        return 0
    except _COMMAND_ERRORS as exc:
        logger.error("命令失败：%s", exc)
        print(f"错误：{exc}")
        return 1
