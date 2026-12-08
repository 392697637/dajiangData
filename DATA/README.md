# DATA

**整理日期** 2026-12-02

## 总结

`DATA` 包含四个数据采集项目和一个数据库同步工具。大疆采集无人机飞行限制区域，高德和天地图采集学校、医院、公园等地图兴趣点（POI），DATAGEO 采集行政区划、建筑、道路、铁路、水系和土地利用等公开地理数据。各项目可独立安装、配置和运行，按项目需求写入 PostgreSQL/PostGIS 或导出 GeoJSON。数据库同步工具负责在源库和目标库之间传输已有的表、函数和视图。

## 项目架构

| 项目目录 | Python 源码包 | 安装后的启动命令 |
|---|---|---|
| `DATADAJIANG/` | [src/datadajiang/](DATADAJIANG/src/datadajiang/) | `datadajiang` |
| `DATAGAODE/` | [src/datagaode/](DATAGAODE/src/datagaode/) | `datagaode` |
| `DATATIANDI/` | [src/datatiandi/](DATATIANDI/src/datatiandi/) | `datatiandi` |
| `DATAGEO/` | [src/datageo/](DATAGEO/src/datageo/) | `datageo` |
| `数据库同步/` | [src/dbsync/](数据库同步/src/dbsync/) | `dbsync` |

### 目录结构

各项目采用相同的源码目录布局。以高德为例，`DATAGAODE/` 是项目根目录，`src/` 收纳源码，`src/datagaode/` 是 Python 实际导入的包。

```text
DATAGAODE/                  # 高德 POI 采集项目根目录
├── .gitignore              # 忽略本机配置、虚拟环境、日志和构建产物
├── requirements.txt        # 运行依赖安装清单
├── pyproject.toml          # 项目定义、打包规范和启动入口
├── README.md               # 安装、配置和使用说明
├── .env                    # 本机数据库连接和 API Key
├── src/                    # 存放项目源码包
│   └── datagaode/          # Python 导入的 datagaode 包
│       ├── __init__.py     # Python 包标记
│       ├── main.py         # 解析命令行参数并启动任务
│       ├── config.py       # 读取环境变量和 .env，设置运行配置
│       └── core/           # 采集、空间计算、去重和入库逻辑
├── tests/                  # 命令行入口测试
├── data/                   # 静态样例数据，按需使用
└── logs/                   # 运行日志，启动时创建
```

### 运行关系

- `requirements.txt` 可用于单独安装运行依赖，清单与 `pyproject.toml` 中声明的运行依赖一致。
- `pyproject.toml` 将启动命令绑定到对应包的 `main:main`。高德的入口是 `datagaode.main:main`。
- `config.py` 按系统环境变量、项目根目录的 `.env`、代码默认值的顺序取值。各项目分别维护自己的数据库连接、API Key 或数据源地址。
- `main.py` 按参数调用各项目的业务模块。DATAGEO 在 `core/` 组织转换流程，数据源、要素处理和成果存储分别位于同级的 `sources/`、`processing/` 和 `storage/`。[DATAGEO 目录说明](DATAGEO/README.md#4-目录说明与项目架构)
- 采集项目将处理后的结果写入项目配置的目标表或结果目录。同步项目按选定范围将数据库对象从源库同步到目标库。

## 各项目介绍与使用

### DATADAJIANG · 大疆禁飞区

#### 介绍

大疆项目采集飞行限制区的名称、类型、级别和空间范围。按省、市、县批量采集时，程序从数据库中的 `jc_sheng`、`jc_shi`、`jc_xian` 读取行政区范围，划分网格后逐格查询，最后按限制区编号 `area_id` 去重。查询单个地点周边时，程序用中心坐标和搜索半径换算矩形查询范围。

#### 使用

安装本项目的依赖，在 `.env` 中设置数据库连接。用于入库的数据库需启用 PostGIS。批量采集默认范围为中国，网格边长默认为 **100 千米**，可通过 `--region` 和 `--grid-size` 指定。单点查询时填写中心坐标和搜索半径，半径单位为**米**。

[大疆安装、数据库配置和单点查询](DATADAJIANG/README.md)

#### 成果

行政区、中心点和自定义矩形查询默认入库，完整且非空的批次会在同一事务中重建 `wrj_jfq_dj` 并写入结果。可用 `--export geojson` 导出到 `DATA/DATADAJIANG/output/`。运行日志保存在 `DATA/DATADAJIANG/logs/`。

### DATAGAODE · 高德 POI

#### 介绍

高德项目支持按行政区、中心点和半径或经纬度矩形采集。按省、市、区县采集时，程序从 `jc_sheng`、`jc_shi` 或 `jc_xian` 读取范围，再按接口返回的区划信息筛选。结果按高德 POI ID 去重。

#### 使用

安装依赖后，在 `.env` 中配置数据库连接和高德 Web 服务 Key。按区县采集可用 `--region` 指定区县名称或编码，网格默认 2 千米。`--grid-size-km` 的单位为千米，`--grid-size` 的单位为米。三种查询方式都可以传入关键词和 POI 分类编码。

[高德安装、API Key 配置和查询参数](DATAGAODE/README.md)

#### 成果

默认写入数据库，也可用 `--export geojson` 导出文件。按行政区采集时按行政代码分表，指定关键词的结果写入带 `_keywords` 后缀的表。中心点和自定义矩形默认写入 `gis_poi_gd`，分类清单可单独写入 `gis_poi_type_gd`。

入库时会重建对应目标表。同一行政区的不同关键词共用一张结果表。终端可查看去重后的数量、入库条数和目标表名，运行日志保存在 `DATA/DATAGAODE/logs/`。

### DATATIANDI · 天地图 POI

#### 介绍

天地图项目支持按行政区、中心点和半径或经纬度矩形采集。按省、市、区县采集时查询 `jc_sheng`、`jc_shi`、`jc_xian`。每次采集都请求天地图搜索接口，入库时按目标 PostgreSQL 表中的 POI 名称去重。

#### 使用

在 `.env` 中配置数据库连接和天地图搜索服务 Key。按区县采集可用 `--region` 指定区县名称或编码，网格默认 2 千米。可以用关键词搜索、通过类别名称逐个搜索，或搭配关键词传入天地图分类编码。`--grid-size-km` 的单位为千米，`--grid-size` 的单位为米。

[天地图安装、搜索服务配置和查询参数](DATATIANDI/README.md)

#### 成果

天地图 POI 采集默认写入 `gis_poi_td_<项目ID>`。东昌府区自动使用项目 ID `d10326d5a9894cd6b8b5bd365a103394`，其他区域使用 `TIANDI_PROJECT_ID` 配置。命令行 `--project-id` 传入值优先。也可以用 `--export geojson` 导出文件。分类清单可单独写入 `gis_poi_type_td`，运行日志保存在 `DATA/DATATIANDI/logs/`。

### DATAGEO · 公开地理数据

#### 介绍

从 OSM（Geofabrik 或 Planet）和 POI86 获取行政区划、建筑、道路、铁路、水系、土地利用、地名和兴趣点。代码先按网站组织，再在网站目录内按数据类型处理字段和几何。完整 OSM 行政面可生成范围面、边界线和代表点。

#### 使用

安装依赖后，把需要处理的地区、网站、数据类型和文件地址写入采集清单。OSM 支持按区域下载提取包，POI86 支持文件直链和本地 GeoJSON、经纬度 CSV、Shapefile。选用数据库输出时，在项目 `.env` 中填写 PostGIS 连接。[DATAGEO 安装、配置与运行](DATAGEO/README.md)

#### 成果

默认在 `DATAGEO/data/output/` 按来源、地区和点线面导出 GeoJSON。入库时，两个网站的同类数据写入同一张 `jc_` 表，并保留来源信息。运行 `init-db` 可一次建立八张图层表及三张省市县业务表。[DATAGEO 图层与表名](DATAGEO/README.md#1-项目简介)

### 数据库同步

#### 介绍

数据库同步工具用于在两个 PostgreSQL 数据库之间传输表结构和数据、函数定义和视图定义。同步表时，程序用 `pg_dump` 从源库导出，再用 `psql` 导入目标库。选择同步全部对象时，依次处理表、函数和视图。

#### 使用

安装本工具的依赖，在 `.env` 中配置源库、目标库连接，在 `config.py` 中配置同步对象，可按 Schema 或对象名称限定范围。同步表前需配置可用的 `pg_dump` 和 `psql`。先查看待同步对象清单，再运行相应的同步操作。表同步默认会删除目标库中的同名表并重新导入。

[数据库同步配置、执行命令和日志](数据库同步/README.md)

#### 成果

同步完成后，可在目标库查看所选表的结构和数据、函数定义或视图定义。终端会汇总实际同步的表、函数和视图数量。对象清单、执行进度和错误记录保存在 `DATA/数据库同步/logs/dbsync_YYYYMMDD.log`。
