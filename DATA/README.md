# DATA

数据采集、数据库同步实现和测试统一存放在本目录。

| 目录 | 用途 |
|---|---|
| [DATADAJIANG](DATADAJIANG/README.md) | 大疆独立入口、配置、数据库连接和依赖 |
| [DATAGAODE](DATAGAODE/README.md) | 高德独立入口、配置、数据库连接和依赖 |
| [DATATIANDI](DATATIANDI/README.md) | 天地图独立入口、配置、数据库连接和依赖 |
| `maindata.py` | 数据库同步入口 |
| `datasettings.py` | 数据库同步连接及对象配置 |
| `src/dbsync.py` | 数据库同步实现 |
| `requirements.txt` | 三个采集项目与数据库同步的汇总依赖 |
| `tests/` | 采集及项目隔离测试 |

三个采集项目可以各自复制运行，使用各自的 `config/settings.py`、`settings.local.json` 和 `requirements.txt`。

从仓库根目录运行：

```powershell
# 安装全部数据工具依赖，也可分别安装各项目的 requirements.txt
pip install -r DATA/requirements.txt

# 三个独立采集入口
python DATA/DATADAJIANG/main.py --region "河南省" --grid-size 200
python DATA/DATAGAODE/main.py --action poidata --region "东昌府区" --grid-size 50000 --keywords "学校"
python DATA/DATATIANDI/main.py --action poidata --region "郑州市" --grid-size 50000 --keywords "公园"

# 数据库同步帮助及离线测试
python DATA/maindata.py --help
python -B -m unittest discover -s DATA/tests -v
```

数据库同步配置位于 `DATA/datasettings.py`，同步日志写入 `DATA/logs/`。各采集项目的日志和输出写入各自项目目录。

详细说明：[高德与天地图](../PGSQL/说明/md_Poi.md)、[数据库同步](../PGSQL/说明/md_DataSync.md)。
