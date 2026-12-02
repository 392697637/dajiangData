# DATA

本目录包含大疆、高德和天地图的独立采集项目。

| 目录 | 用途 |
|---|---|
| [DATADAJIANG](DATADAJIANG/README.md) | 大疆独立入口、配置、数据库连接和依赖 |
| [DATAGAODE](DATAGAODE/README.md) | 高德独立入口、配置、数据库连接和依赖 |
| [DATATIANDI](DATATIANDI/README.md) | 天地图独立入口、配置、数据库连接和依赖 |

三个采集项目可以各自复制运行，使用各自的 `config/settings.py`、`settings.local.json` 和 `requirements.txt`。

以下命令从仓库根目录运行。先安装所需项目的依赖，再使用对应入口。

```powershell
python -m pip install -r DATA/DATADAJIANG/requirements.txt
python DATA/DATADAJIANG/main.py --region "河南省" --grid-size 200

python -m pip install -r DATA/DATAGAODE/requirements.txt
python DATA/DATAGAODE/main.py --action poidata --region "东昌府区" --grid-size 50000 --keywords "学校"

python -m pip install -r DATA/DATATIANDI/requirements.txt
python DATA/DATATIANDI/main.py --action poidata --region "郑州市" --grid-size 50000 --keywords "公园"
```

各采集项目的日志和输出写入各自项目目录。更多采集示例见 [高德与天地图说明](../PGSQL/说明/md_Poi.md)。
