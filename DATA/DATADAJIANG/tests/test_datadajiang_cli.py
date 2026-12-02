"""通过 Python 模块入口检查 DATADAJIANG 的命令行帮助。"""

import subprocess
import sys


# 验证帮助命令正常退出，并显示用法和行政区参数。
def test_cli_help():
    result = subprocess.run(
        [sys.executable, "-m", "datadajiang.main", "--help"],
        check=True,
        capture_output=True,
    )
    assert b"usage:" in result.stdout
    assert b"--region" in result.stdout
