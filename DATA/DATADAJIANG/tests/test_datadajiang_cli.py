"""通过 Python 模块入口检查 DATADAJIANG 的命令行帮助。"""

import subprocess
import sys


# 验证帮助命令正常退出，并显示三种查询方式和两种输出的调用示例。
def test_cli_help():
    result = subprocess.run(
        [sys.executable, "-m", "datadajiang.main", "--help"],
        check=True,
        capture_output=True,
    )
    assert b"usage:" in result.stdout
    assert b"datadajiang --region 410102" in result.stdout
    assert b"datadajiang --lat 34.72 --lng 113.62 --radius 5000" in result.stdout
    assert b"datadajiang --bounds 113.50 34.60 113.80 34.90" in result.stdout
    assert b"--export db" in result.stdout
    assert b"--export geojson" in result.stdout
    assert b"--output-geojson" in result.stdout
