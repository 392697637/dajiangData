# DATAGEO · 公开地理数据采集

**整理日期** 2026-12-02

## 1. 项目简介

DATAGEO 按数据源清单采集行政区划、建筑、道路、铁路、水系和土地利用数据。每条配置独立指定网站地址或本地文件、图层和目标表。同一次运行可处理多个来源，按点、线、面写入 PostGIS 或导出 GeoJSON。现有适配器支持 OSM PBF 和 WGS 84 GeoJSON。[Geofabrik 数据下载说明](https://www.geofabrik.de/en/data/download.html) · [GeoJSON 坐标规范](https://www.rfc-editor.org/rfc/rfc7946.html#section-4)

| 图层 | 采集内容 | 几何类型 |
|---|---|---|
| `admin` | 行政区划边界、代表点和有 `place` 标注的地名点 | 点、线、面 |
| `building` | 建筑轮廓和标为建筑物的节点，保留类型、楼层和高度等已有标签 | 点、面 |
| `road` | 道路、步道等标有 `highway` 的线，包括环岛 | 线 |
| `railway` | 铁路、地铁、轻轨和有轨电车等轨道 | 线 |
| `water` | 河流、溪流、运河等中心线，以及湖泊、河道和水库等水面 | 线、面 |
| `landuse` | 居住、工业、商业、农业等土地利用区域 | 面 |

通用地理要素保留原始 OSM ID、名称和 `properties.tags`，实际覆盖范围与属性完整度取决于源数据。[OSM 数据模型](https://wiki.openstreetmap.org/wiki/Data_model) · [OSM 建筑属性](https://wiki.openstreetmap.org/wiki/Building_attributes)

### 行政区划分级

行政面可生成同一 OSM ID 的范围面、边界线和面内代表点。源数据中标注的地名节点和开放行政边界线也会导出，通过 `representation` 区分。乡镇和村级要素的覆盖取决于提取包及当地 OSM 标注情况。缺失边界成员的行政关系会计入运行清单。[Geofabrik 提取范围说明](https://download.geofabrik.de/technical.html)

| 输出级别 | 含义 | 内置中国 OSM 级别 |
|---|---|---:|
| `country` | 国家 | 2 |
| `province` | 省级 | 4 |
| `city` | 地市级 | 5 |
| `county` | 县级 | 6 |
| `township` | 乡镇级 | 8 |
| `village` | 村级 | 10 |

国家级边界使用 `admin_level=2`。其他国家及特殊区划可以通过 `--level-map` 设置对应关系，未映射的边界保留为 `admin_level_XX`。地名节点可以按 `place` 分类，`level_source=place` 标记其来源。[OSM 中国行政区划标签](https://wiki.openstreetmap.org/wiki/China/Boundaries)

每次导出的 `manifest.json` 记录来源、图层条数、缺失边界和许可信息。对外使用数据时保留 OpenStreetMap 署名和 ODbL 许可说明。[OpenStreetMap 版权与许可](https://www.openstreetmap.org/copyright)

## 2. 环境要求

- Python 3.10 或更高版本，以及 pip。
- 在线采集需要访问 Geofabrik 或 OSM Planet。离线转换使用已有的 OSM XML 或 PBF 文件。
- 写入数据库需要可连接的 PostgreSQL 数据库，并在该库启用 PostGIS 扩展。[PostGIS 安装说明](https://postgis.net/documentation/getting_started/)
- 全球 Planet 和节点索引均占用大量磁盘空间。项目对全球和体积较大的提取包自动启用磁盘索引。[OSM Planet 文件列表](https://planet.openstreetmap.org/pbf/) · [Osmium 索引类型](https://docs.osmcode.org/osmium/latest/osmium-index-types.html)

## 3. 安装

```powershell
# 从仓库根目录进入项目
cd DATA/DATAGEO

# 创建并激活本项目的虚拟环境
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 安装运行依赖并注册 datageo 命令
python -m pip install -e .
```

`requirements.txt` 是运行依赖安装清单，`pyproject.toml` 定义包和命令行入口。

## 4. 目录说明与项目架构

```text
DATAGEO/
├── .env.example                  # 本机配置模板
├── .gitignore                     # 忽略本机配置、下载缓存、输出和虚拟环境
├── README.md                      # 项目说明
├── pyproject.toml                 # 包配置、依赖声明与命令行入口
├── requirements.txt               # 运行依赖安装清单
├── src/                           # Python 源码目录
│   └── datageo/                   # 地理数据采集源码包
│       ├── __init__.py            # Python 包标记
│       ├── main.py                # 启动命令行和运行日志
│       ├── config.py              # 加载项目 .env 和系统环境变量
│       ├── cli/                   # 命令行参数与命令执行
│       │   ├── __init__.py        # 命令行子包标记
│       │   ├── arguments.py       # 定义 run、regions、fetch、convert 的参数
│       │   └── commands.py        # 执行区域查询、采集和本地转换命令
│       ├── core/                  # 坐标转换、数据写入、文件导出和日志
│       │   ├── __init__.py        # 核心模块子包标记
│       │   ├── coordinates.py     # 转换 OSM 几何，生成 PostGIS 坐标转换表达式
│       │   ├── database.py        # 管理数据库事务、空间表建表和按编码批量写入
│       │   ├── geojson.py         # 流式导出 GeoJSON 和 JSON 成果清单
│       │   ├── logger.py          # 按日期写入命令日志
│       │   └── workflow.py        # 选择节点索引，并调度解析、导出和入库
│       ├── sources/               # 查询数据源并下载原始文件
│       │   ├── __init__.py        # 数据源子包标记
│       │   ├── catalog.py         # 读取并校验多源清单
│       │   ├── download.py        # 下载并校验原始文件，按来源缓存
│       │   ├── geojson.py         # 读取并校验 GeoJSON 数据源文件
│       │   └── osm.py             # 查询 Geofabrik 区域目录并读取 PBF 文件头
│       ├── processing/            # 解析要素，筛选图层并生成空间几何
│       │   ├── __init__.py        # 数据处理子包标记
│       │   ├── admin.py           # 筛选省、市、县边界，统一编码并去重
│       │   ├── geojson_features.py # 统一 GeoJSON 要素的编号、属性和几何类型
│       │   ├── layers.py          # 定义建筑、道路、水系等图层的匹配规则
│       │   ├── levels.py          # 识别行政级别并应用国家映射
│       │   └── osm_features.py    # 从 OSM 对象提取点、线、面
│       └── storage/               # 按图层管理 PostGIS 存储规则
│           ├── __init__.py        # 存储子包标记
│           ├── storage.py         # 通用要素与行政区划入库总入口
│           ├── features.py        # 通用 features 表和批量写入规则
│           ├── admin/             # 行政区划与地名点，支持点、线、面
│           │   ├── __init__.py    # 行政图层的几何类型
│           │   ├── tables.py      # 查询上级区划，统一提交三张基础表
│           │   ├── jc_sheng.py    # 省表字段与记录映射
│           │   ├── jc_shi.py      # 市表字段与所属省映射
│           │   └── jc_xian.py     # 县表字段与所属省、市映射
│           ├── building/          # 建筑节点和轮廓，支持点、面
│           │   └── __init__.py    # 建筑图层的几何类型
│           ├── road/              # 道路、步道和环岛，支持线
│           │   └── __init__.py    # 道路图层的几何类型
│           ├── railway/           # 铁路、地铁、轻轨和有轨电车，支持线
│           │   └── __init__.py    # 铁路图层的几何类型
│           ├── water/             # 河流中心线与水面，支持线、面
│           │   └── __init__.py    # 水系图层的几何类型
│           └── landuse/           # 居住、工业、商业和农业用地，支持面
│               └── __init__.py    # 土地利用图层的几何类型
├── data/                           # 本地样例和下载数据
│   ├── cache/                      # 在线采集时创建的原始数据缓存
│   ├── output/                     # 自动创建的分层 GeoJSON 成果目录
│   └── samples/                    # 离线转换用的样例数据
│       └── sample.osm              # 包含行政区划和常用地理图层的合成样例
├── logs/                           # 自动生成的每日运行日志
└── tests/                          # 自动化测试
    └── test_workflow.py            # 图层转换、行政级别和下载缓存测试
```

`main.py` 启动命令行，`cli/` 管理参数和命令执行。`sources/` 获取原始数据，`processing/` 把 OSM 或 GeoJSON 转为统一的点、线、面。`core/workflow.py` 调度转换与输出，由 `core/geojson.py` 写文件，或由 `storage/storage.py` 按清单选表入库。省、市、县的基础表定义集中在 `storage/admin/`。

`fetch` 和 `convert` 导出的 GeoJSON 保存在 `data/output/<地区>/<批次>/` 的 `point/`、`line/`、`polygon/` 目录下。行政区划文件按级别命名，如 `polygon/county.geojson`。其他文件按图层命名，如 `polygon/building.geojson`、`line/road.geojson`。`manifest.json` 记录所选图层、输出文件及要素条数。批次目录在处理成功后发布。

命令进度、成果位置或入库条数、失败原因写入 `logs/datageo_YYYYMMDD.log`。坐标模块支持用 PostGIS 按目标 SRID 重投影。当前采集成果使用 WGS 84（EPSG:4326）。[PostGIS ST_Transform 文档](https://postgis.net/docs/ST_Transform.html)

`run --save-to-db` 默认以图层名为表名，也可按点、线、面指定不同表。每张表保存 `source_id`、`feature_id`、`region`、`geometry_type`、`layer`、`geom` 和 `properties` 等字段。首次写入时自动建表和空间索引。重复运行会更新同一来源、地区、几何类别、图层和编号的记录。同一来源的各目标表使用一个事务。原 `fetch` 和 `convert` 命令的 `--save-to-db` 写入 `datageo.features`。

`run` 导出的目录为 `data/output/<来源>/<地区>/<批次>/<几何类型>/`，每批的 `manifest.json` 记录来源和各文件条数。GeoJSON 适配器按实际几何区分点、线、面，拆分混合几何集合，统一为二维 WGS 84，经度在前。来源署名和许可可填写在清单里。某个来源失败时，命令继续处理其余来源，并在结束时返回退出码 `1`。

### 多源采集清单

运行 `datageo run` 时，用 `--config` 指定自己的 JSON 清单。清单顶层为对象，`sources` 字段为来源数组。每个来源使用独立 ID，同一网站上的不同图层分别填写。

| 字段 | 用途 |
|---|---|
| `id`、`region` | 来源 ID 与地区 ID，使用小写字母、数字、连字符或下划线 |
| `format` | `osm-pbf` 表示 OSM PBF，`geojson` 表示 GeoJSON |
| `url` 或 `path` | 网站的数据下载地址或本地文件，二选一。相对路径以清单所在目录为基准 |
| `layer`、`geometries` | 一个图层，以及需要的点、线、面。省略 `geometries` 时用该图层支持的全部几何类型 |
| `table`、`tables` | 默认目标表与按 `point`、`line`、`polygon` 覆盖的表名。表位于 `.env` 指定的 schema |
| `id_field` | GeoJSON 属性中的要素编号。省略时读取要素 `id`，缺失时使用内容哈希 |
| `country_code`、`level_field`、`code_field` | 国家代码提示，以及 GeoJSON 的级别、区划编码字段，后两项默认 `level` 和 `admin_code_cn` |
| `admin_tables` | 设为 `true` 并入库时，将中国行政面按级别写入 `public.jc_sheng`、`public.jc_shi`、`public.jc_xian` |
| `attribution`、`license` | 来源署名和许可 |

### 省、市、县行政区划基础表

`--save-admin-to-db` 使用项目 `.env` 的 PostgreSQL 连接，将中国行政区划面写入 `public.jc_sheng`、`public.jc_shi` 和 `public.jc_xian`。目标库需启用 PostGIS。缺少表时，程序以连接账号创建表、自增主键和空间索引。目标表已存在时，按 `shengcode`、`shicode`、`xiancode` 更新或插入，已有 `gid`、非空区划 ID 和省级业务表配置保留。建表和写入在同一事务内提交。

从 OSM 标签提取区划编码，将省级两位码、地市四位码统一补到六位。用区划编码关联上级省、市，优先使用当次采集的上级名称，也可从数据库现有记录读取。新记录的区划 ID 使用 `156` 加六位编码。缺少有效编码的行政面跳过并反馈数量。[OSM 中国行政区划编码](https://wiki.openstreetmap.org/wiki/Key:ref:admin:CN)

## 5. .env 配置项说明

在项目目录复制 `.env.example` 为 `.env` 后即可调整路径、下载配置和数据库连接。已有 `.env` 可直接追加数据库配置。系统环境变量优先于 `.env`。

| 配置项 | 用途 |
|---|---|
| `DATAGEO_CACHE_DIR` | PBF 和 GeoJSON 原始数据缓存目录，默认 `data/cache` |
| `DATAGEO_OUTPUT_DIR` | GeoJSON 输出目录，默认 `data/output` |
| `DATAGEO_INDEX_URL` | Geofabrik 区域目录地址 |
| `DATAGEO_PLANET_URL` | 全球 Planet PBF 地址 |
| `DATAGEO_TIMEOUT` | 连接和读取超时配置 |
| `DATAGEO_DB_HOST` | PostgreSQL 地址，默认 `127.0.0.1` |
| `DATAGEO_DB_PORT` | PostgreSQL 端口，默认 `5432` |
| `DATAGEO_DB_NAME` | 目标数据库名，入库时必填 |
| `DATAGEO_DB_USER` | 数据库用户，入库时必填 |
| `DATAGEO_DB_PASSWORD` | 数据库用户密码，填入本机 `.env` |
| `DATAGEO_DB_SCHEMA` | `--save-to-db` 成果表的 schema，默认 `datageo` |

在目标数据库中启用 PostGIS。首次运行时，入库账号需要有创建目标 schema 和成果表的权限，已有成果表时需要查询、插入和更新权限。[PostGIS 扩展说明](https://postgis.net/documentation/getting_started/)

```sql
CREATE EXTENSION IF NOT EXISTS postgis;
```

## 6. 运行示例

省略 `--layer` 时采集行政区划。可重复传入 `--layer` 选择多个图层，或用 `--layer all` 处理全部图层。`--geometry` 筛选点、线、面，`--level` 筛选行政区划级别。

```powershell
# 将路径替换为自己的数据源清单，默认导出 GeoJSON
datageo run --config .\sources.json

# 使用清单中每个来源配置的目标表入库
datageo run --config .\sources.json --save-to-db

# 将 water 替换为清单中的来源 ID，只刷新该来源
datageo run --config .\sources.json --source water --refresh

# 查看地区 ID
datageo regions --parent asia

# 下载中国提取包，输出各级行政区划的点、线和面
datageo fetch --region china --country-code CN

# 采集同一地区的行政区划和建筑
datageo fetch --region liechtenstein --layer admin --layer building

# 只输出县级和村级的点、面图层
datageo fetch --region china --country-code CN --geometry polygon --geometry point --level county --level village

# 使用自带的合成样例离线导出全部图层
datageo convert --input data/samples/sample.osm --region sample --country-code CN --layer all

# 将样例写入 .env 指定的 PostGIS 数据库
datageo convert --input data/samples/sample.osm --region sample --country-code CN --layer all --save-to-db

# 采集中国行政区划，将省、市、县边界写入三张基础表
datageo fetch --region china --save-admin-to-db

# 使用已有的中国 OSM PBF，只写入县级区划
datageo convert --input D:/osm/china-latest.osm.pbf --region china --level county --save-admin-to-db

# 转换已有的全球 Planet 文件，输出国家级几何
datageo convert --input D:/osm/planet-latest.osm.pbf --region world --level country
```

`fetch` 和 `convert` 都接受 `--save-to-db` 和 `--save-admin-to-db`。使用 `--save-admin-to-db` 时，可用 `--level province`、`--level city` 或 `--level county` 筛选写入级别。默认导出 GeoJSON，可用 `--output` 指定文件目录。入库成功后终端显示成果表、地区和处理条数。

`datageo fetch --region world` 会下载全球 Planet。默认优先复用本地缓存，`--refresh` 会重新下载。单国提取包可通过 `--country-code` 指定级别映射所用的国家提示，优先使用要素自身的 ISO 标签。按 `--level 6` 可直接筛选 OSM 原始级别。

自定义映射文件用国家代码作为外层键，用 OSM 原始数字作为内层键。例如 `{"DE":{"4":"province"}}`。将文件路径传给 `--level-map` 后即可按规则生成对应图层。

## 7. 测试命令

```powershell
# 安装项目以及 pytest 测试依赖
python -m pip install -e ".[test]"

# 运行图层转换、行政级别和下载缓存测试
python -m pytest
```
