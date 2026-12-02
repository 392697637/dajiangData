"""大疆独立命令行入口。"""

import sys
from pathlib import Path

if __package__:
    from .cli import main
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from DATA.DATADAJIANG.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
