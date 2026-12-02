# DATA

数据采集、数据库同步实现和测试统一存放在本目录。

| 目录 | 用途 |
|---|---|
| [DATADAJIANG](DATADAJIANG/README.md) | 大疆独立入口、配置、数据库连接和依赖 |
| [DATAGAODE](DATAGAODE/README.md) | 高德独立入口、配置、数据库连接和依赖 |
| [DATATIANDI](DATATIANDI/README.md) | 天地图独立入口、配置、数据库连接和依赖 |
| `src/dbsync.py` | 数据库同步实现，由仓库根目录 `maindata.py` 调用 |
| `tests/` | 采集及项目隔离测试 |

三个采集项目可以各自复制运行，使用各自的 `config/settings.py`、`settings.local.json` 和 `requirements.txt`。

从仓库根目录运行：

```powershell
python DATA/DATAGAODE/main.py --action poidata --region "东昌府区" --grid-size 50000 --keywords "学校"
python -B -m unittest discover -s DATA/tests -v
```
