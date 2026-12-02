# DATA

**整理日期** 2026-12-02

`DATA` 包含大疆、高德、天地图的独立采集项目和数据库同步工具。高德与天地图采集学校、医院、公园等兴趣点（POI），支持按行政区或经纬度矩形采集。

## 项目入口

| 目录 | 用途 |
|---|---|
| [DATADAJIANG](DATADAJIANG/README.md) | 采集大疆地图的无人机飞行限制数据 |
| [DATAGAODE](DATAGAODE/README.md) | 采集高德地图 POI，支持按区县查询和分表入库 |
| [DATATIANDI](DATATIANDI/README.md) | 采集天地图 POI，支持按类型名称批量搜索 |
| [数据库同步](数据库同步/md_DataSync.md) | 在 PostgreSQL 数据库之间同步表数据 |

三个采集项目可各自复制运行。每个项目都有独立的 `main.py`、`requirements.txt`、`config/settings.py` 和本机配置 `settings.local.json`，可分别设置 API Key 和数据库连接。

## 高德与天地图通用参数

| 参数 | 用途 |
|---|---|
| `--action poidata` | 采集 POI。省略 `--action` 时执行此操作 |
| `--action poitype` | 查看 POI 类型列表 |
| `--save-poi-to-db` | 将类型列表写入数据库，配合 `poitype` 使用 |
| `--region` | 按行政区名称采集 |
| `--lat-min`、`--lat-max`、`--lng-min`、`--lng-max` | 按经纬度矩形采集。四项须填写完整，与 `--region` 二选一 |
| `--grid-size` | 按行政区采集时设置网格边长，单位为米 |
| `--keywords` | 按关键词采集，如 `学校`。`all` 或 `全部` 按各项目的类型规则搜索 |

POI 默认写入各自配置的 PostgreSQL 数据库，目标库需启用 PostGIS。POI 表保存名称、分类、地址、经纬度、空间点位（`geom`）、原始接口数据（`raw_data`）和采集信息（`metadata`）。类型表保存分类编码、名称、上级编码和层级。

采集请求默认超时为 30 秒，默认请求间隔为 0.2 秒。入库条数可在终端查看，运行日志保存在各项目的 `logs/crawler_YYYYMMDD.log`。
