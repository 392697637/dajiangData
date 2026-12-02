"""通过项目入口检查命令行帮助。"""

import subprocess
import sys


def test_cli_help():
    result = subprocess.run(
        [sys.executable, "-m", "datatiandi.main", "--help"],
        check=True,
        capture_output=True,
    )
    assert b"usage:" in result.stdout
    assert b"--action" in result.stdout
