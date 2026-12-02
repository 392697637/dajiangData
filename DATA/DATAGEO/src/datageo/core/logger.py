"""记录 DATAGEO 命令的进度、成果和失败原因。"""

import logging
from contextlib import contextmanager
from datetime import date


# 每次命令打开当日的日志文件，退出时关闭文件句柄。
@contextmanager
def run_logger(directory):
    directory.mkdir(parents=True, exist_ok=True)
    logger = logging.Logger("datageo", level=logging.INFO)
    handler = logging.FileHandler(directory / f"datageo_{date.today():%Y%m%d}.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    try:
        yield logger
    finally:
        logger.removeHandler(handler)
        handler.close()
