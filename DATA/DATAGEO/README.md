# DATAGEO · 公开地理数据采集

**整理日期** 2026-12-03

## 1. 项目简介

DATAGEO 可从多个网站采集中国境内的公开地理数据。随项目提供的 `sources.web.json` 包含 10 个网站的 API 或数据直链，覆盖下面的八类图层，包含全国级、山东、上海、武汉、香港和澳门数据。一次运行可按点、线、面导出 WGS 84 GeoJSON，或按类型写入 PostGIS。[Geofabrik 中国数据下载](https://download.geofabrik.de/asia/china/) · [POI86 中国矢量数据](https://www.poi86.com/poi/amap/province/100000.html)

| 图层 | 统一目标表 | 几何类型 | 采集内容与业务字段 |
|---|---|---|---|
| `admin` | `jc_admin` | 点、线、面 | 区划编码、级别、上级编码、国家代码、边界或代表点的表现形式 |
| `building` | `jc_building` | 点、面 | 建筑类型、用途、材质、地址、楼层与高度（米） |
| `road` | `jc_road` | 线 | 道路等级、路线编号、路面、单行、限速、桥梁、隧道、车道数、路宽（米） |
| `railway` | `jc_railway` | 线 | 轨道类型、线路编号、轨距、电气化、运营方、轨道数 |
| `water` | `jc_water` | 线、面 | 河流、溪流、运河的中心线和湖泊、水库等水面，保留水系类型、季节性、宽度（米） |
| `landuse` | `jc_landuse` | 面 | 居住、工业、商业、农业等用地，保留用地类型、地表类型、管理方 |
| `place` | `jc_place` | 点 | 地名类型、别名、首府标记、人口 |
| `poi` | `jc_poi` | 点 | 兴趣点分类、分类编码、地址、运营方、营业时间 |

多个来源使用同一张类型表，通过 `provider` 和 `source_id` 追溯来源。OSM 标签和网站原始属性随数据保存。每个网站的图层覆盖及属性完整度取决于实际取得的数据。

### 中国境内数据的 10 个网站

| 网站 | 清单中的来源 ID | 采集内容 | 官方入口 |
|---|---|---|---|
| OpenStreetMap France | `osm-shanghai`、`osm-macau` | 上海和澳门 PBF，按 OSM 标签提取八类图层 | [中国区域 PBF 下载目录](https://download.openstreetmap.fr/extracts/asia/china/) |
| geoBoundaries | `geoboundaries-cn-provinces` | 中国省级行政区划面 | [中国 ADM1 元数据 API](https://www.geoboundaries.org/api/current/gbOpen/CHN/ADM1/) |
| GeoJSON.cn | `geojson-cn-shandong-cities` | 山东省各地级市边界，含聊城，固定为 WGS 84 版 1.5.1 | [中国地图接口](https://geojson.cn/data/atlas/china) |
| GitHub China-GeoData | `china-geodata-national` | 中国国家级边界面 | [China-GeoData](https://github.com/Supeset/China-GeoData) |
| ArcGIS Online | `arcgis-liaocheng-railway`、`arcgis-yangtze-river` | 与聊城市区范围相交的铁路线、与武汉查询范围相交的长江干流 | [国家铁路线](https://services7.arcgis.com/m6uLpqj7MgjPU371/ArcGIS/rest/services/Mainland/FeatureServer/4) · [中国河流](https://services3.arcgis.com/vQ3OYhyPnynK3Zqb/ArcGIS/rest/services/Rivers_of_China/FeatureServer/0) |
| 香港空间数据共享平台 CSDI | `hk-csdi-place-names` | 九龙及周边样例的地名点、地名 ID 和分类，名称文本在来源的关联表 | [香港 CSDI WFS 接口](https://portal.csdi.gov.hk/csdi-webpage/doc/GeoSpatialServices/) |
| 香港政府开放数据平台 | `hk-data-gov-tram-stops` | 香港电车站 POI，保留各线路对应的站点记录 | [公共交通路线和站点](https://data.gov.hk/tc-data/dataset/hk-td-tis_23-routes-fares-geojson) |
| HDX / HOT | `hdx-macau-railways`、`hdx-macau-waterways` | 澳门轨道和水系 | [轨道数据](https://data.humdata.org/dataset/hotosm_mac_railways) · [水系数据](https://data.humdata.org/dataset/hotosm_mac_waterways) |
| Open-Meteo | `open-meteo-liaocheng-place` | 聊城地名点，查询限制在中国 | [地名查询 API](https://open-meteo.com/en/docs/geocoding-api) |
| GeoNames | `geonames-cn-places` | 中国国家包中的城市、镇、村等聚落点 | [按国家下载的说明](https://www.geonames.org/export) |

可在项目目录批量运行，也可用 `--source` 选择指定数据源。清单的 `url` 字段包含完整查询地址或数据直链。上海 OSM 提取包覆盖八类图层，其它数据源按表中地区和图层补充。

```powershell
datageo run --config .\sources.web.json
datageo run --config .\sources.web.json --source geojson-cn-shandong-cities --source arcgis-liaocheng-railway --source open-meteo-liaocheng-place
datageo run --config .\sources.web.json --source osm-shanghai --refresh
datageo run --config .\sources.web.json --save-to-db
```

ArcGIS REST 示例用 URL 中的 `geometry` 设置查询范围，返回与范围相交的完整要素几何。香港 WFS 示例用 URL 中的 `bbox`、`count` 和 `startIndex` 控制区域与分页。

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
- 在线采集需要访问清单中的数据地址。离线采集直接读取已有文件。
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
├── .env                          # 本机环境配置，由使用者填写数据库连接
├── .gitignore                     # 忽略本机配置、下载缓存、输出和虚拟环境
├── README.md                      # 项目说明
├── pyproject.toml                 # 包配置、依赖声明与命令行入口
├── requirements.txt               # 运行依赖安装清单
├── sources.web.json               # 10 个网站的在线采集清单
├── src/                           # Python 源码目录
│   └── datageo/                   # 地理数据采集源码包
│       ├── __init__.py            # Python 包标记
│       ├── main.py                # 启动命令行和运行日志
│       ├── config.py              # 加载项目 .env 和系统环境变量
│       ├── cli/                   # 命令行参数与命令执行
│       │   ├── __init__.py        # 命令行子包标记
│       │   ├── arguments.py       # 定义采集、转换和数据库维护命令的参数
│       │   └── commands.py        # 执行建表、备份、清空、重建、区域查询、采集和转换
│       ├── core/                  # 坐标转换、数据写入、文件导出和日志
│       │   ├── __init__.py        # 核心模块子包标记
│       │   ├── coordinates.py     # 转换 OSM 几何，生成 PostGIS 坐标转换表达式
│       │   ├── database.py        # 管理数据库事务、空间表建表和按编码批量写入
│       │   ├── geojson.py         # 流式导出 GeoJSON 和 JSON 成果清单
│       │   ├── logger.py          # 按日期写入命令日志
│       │   └── workflow.py        # 选择节点索引，并调度解析、导出和入库
│       ├── sources/               # 数据源客户端与标签映射
│       │   ├── __init__.py        # 数据源子包标记
│       │   ├── catalog.py         # 读取并校验多源清单
│       │   ├── download.py        # 下载并校验原始文件，按来源缓存
│       │   ├── download_links.py  # 从 geoBoundaries 元数据获取下载地址
│       │   ├── gazetteers.py       # 读取 Open-Meteo 中国查询和 GeoNames 国家包
│       │   ├── geojson.py         # 读取并校验 GeoJSON 数据源文件
│       │   ├── overpass.py        # 按图层与范围查询 OSM XML
│       │   ├── geofabrik/         # OSM 区域提取包和 Planet 文件
│       │   │   ├── __init__.py    # Geofabrik 子包标记
│       │   │   ├── client.py      # 读取区域目录并下载、校验 PBF
│       │   │   ├── parser.py      # 读取 OSM 节点、路径及关系并生成几何
│       │   │   ├── mapping.py     # 汇总各类型的 OSM 标签规则
│       │   │   ├── admin.py       # 行政区划几何与属性
│       │   │   ├── building.py    # 建筑点及建筑轮廓标签
│       │   │   ├── road.py        # 道路、步道及环岛标签
│       │   │   ├── railway.py     # 铁路与城市轨道标签
│       │   │   ├── water.py       # 水线和水面标签
│       │   │   ├── landuse.py     # 土地利用标签
│       │   │   ├── place.py       # 地名点标签
│       │   │   └── poi.py         # 兴趣点标签
│       │   └── poi86/             # POI86 数据文件适配
│       │       ├── __init__.py    # POI86 子包标记
│       │       ├── client.py      # 下载和读取 GeoJSON、CSV、Shapefile
│       │       ├── mapping.py     # 按类型应用字段别名和行政级别转换
│       │       ├── admin.py       # 区划编码、级别和上级字段映射
│       │       ├── building.py    # 建筑类型、楼层和高度字段映射
│       │       ├── road.py        # 道路等级和路线编号字段映射
│       │       ├── railway.py     # 轨道类型和路线编号字段映射
│       │       ├── water.py       # 水系类型字段映射
│       │       ├── landuse.py     # 土地利用类型字段映射
│       │       ├── place.py       # 地名类型和别名字段映射
│       │       └── poi.py         # 兴趣点分类和地址字段映射
│       ├── processing/            # 解析要素，筛选图层并生成空间几何
│       │   ├── __init__.py        # 数据处理子包标记
│       │   ├── admin.py           # 筛选省、市、县边界，统一编码并去重
│       │   ├── attributes.py      # 提取各类型的统一业务字段
│       │   ├── geojson_features.py # 统一 GeoJSON 要素的编号、属性和几何类型
│       │   ├── layers.py          # 定义类型、支持的几何和 jc_ 表名
│       │   └── levels.py          # 识别行政级别并应用国家映射
│       └── storage/               # 按图层管理 PostGIS 存储规则
│           ├── __init__.py        # 存储子包标记
│           ├── admin.py           # 省、市、县三张业务表的字段、映射和入库
│           ├── features.py        # 八张统一图层表的建表、索引和批量写入
│           ├── maintenance.py     # 图层表的带时间备份、清空和重建
│           └── storage.py         # 建表及入库入口，负责按类型分发表和事务
├── data/                           # 本地样例和下载数据
│   ├── cache/                      # 在线采集时创建的原始数据缓存
│   ├── output/                     # 自动创建的分层 GeoJSON 成果目录
│   └── samples/                    # 离线转换用的样例数据
│       └── sample.osm              # 包含行政区划和常用地理图层的合成样例
├── logs/                           # 自动生成的每日运行日志
└── tests/                          # 自动化测试
    └── test_workflow.py            # 图层转换、行政级别和下载缓存测试
```

`core/workflow.py` 调用网站适配器和统一输出流程。来源新增后使用 `processing/layers.py` 的图层定义，与已有来源共用目标表和 GeoJSON 输出规则。

`fetch` 和 `convert` 导出的 GeoJSON 保存在 `data/output/<地区>/<批次>/` 的 `point/`、`line/`、`polygon/` 目录下。行政区划文件按级别命名，如 `polygon/county.geojson`。其他文件按图层命名，如 `polygon/building.geojson`、`line/road.geojson`。`manifest.json` 记录所选图层、输出文件及要素条数。批次目录在处理成功后发布。

命令进度、成果位置或入库条数、失败原因写入 `logs/datageo_YYYYMMDD.log`。坐标模块支持用 PostGIS 按目标 SRID 重投影。当前采集成果使用 WGS 84（EPSG:4326）。[PostGIS ST_Transform 文档](https://postgis.net/docs/ST_Transform.html)

`init-db` 一次建立八张统一图层表和三张省、市、县业务表。`run`、`fetch` 和 `convert` 的 `--save-to-db` 都写入对应的 `jc_` 图层表，首次写入时也会创建缺少的图层表。每张图层表带有空间索引，保存 `provider`、`source_id`、`feature_id`、`region`、`geometry_type`、`layer`、`geom`、`properties` 和业务字段。用同一份清单重复入库时，按网站、清单来源 ID、地区、几何类型、图层和要素编号更新记录。

再次运行 `init-db` 可为已有图层表补齐新增列。新列的值在重新导入数据时填入，缺少对应原始属性的记录留空。限速和轨距保留来源写法，方便区分单位或多个值。

### 备份、清空与新增

每种地理数据使用一张 `jc_` 图层表。维护命令读取 `.env` 的 `DATAGEO_DB_SCHEMA`，用 `--layer` 选择一种数据，可重复指定以处理多种数据，省略时处理全部八类。

| 操作 | 命令 | 执行结果 |
|---|---|---|
| 备份 | `backup-db` | 复制数据、字段和索引到同一 schema 的备份表，原表可继续使用 |
| 清空 | `clear-db` | 先备份再清空原表记录，保留表结构、索引和引用该表的视图 |
| 新增表 | `init-db` | 创建缺少的表，已有表补齐新增字段 |
| 新增数据 | `run --config .\sources.json --save-to-db` | 把清单里的数据写入相应图层表，同来源、同编号的记录按入库规则更新 |
| 重建 | `reset-db` | 先备份旧表，再用原名创建新版空表。缺失的表直接创建 |

备份名使用北京时间，例如 `jc_road_bak_20261203_093000_123456`。终端显示备份表名和行数。清空、重建都把备份和变更放在同一个事务里。清空时若被其他表的外键引用阻止，或重建时若被视图等依赖阻止，整批回滚。[PostgreSQL 清空表说明](https://www.postgresql.org/docs/17/sql-truncate.html) · [PostgreSQL 删除表说明](https://www.postgresql.org/docs/17/sql-droptable.html)

`run` 导出的目录为 `data/output/<来源>/<地区>/<批次>/<几何类型>/`，每批的 `manifest.json` 记录来源和各文件条数。GeoJSON 适配器按实际几何区分点、线、面，拆分混合几何集合，统一为二维 WGS 84，经度在前。来源署名和许可可填写在清单里。某个来源失败时，命令继续处理其余来源，并在结束时返回退出码 `1`。

### 多源采集清单

运行 `datageo run` 时，用 `--config` 指定 JSON 清单。`sources` 每项填写一个网站、数据类型和数据位置，并使用独立 ID。把需要采集的类型列入同一份清单，运行一次即可逐项入库或逐项导出。

| 字段 | 用途 |
|---|---|
| `id`、`region` | 来源 ID 与地区 ID，使用小写字母、数字、连字符或下划线 |
| `provider` | `osm` 为 Geofabrik 或 OSM Planet，`poi86` 为 POI86，`geojson` 为通用 GeoJSON。其它网站使用 `sources.web.json` 中对应的值 |
| `format` | 支持 `osm-pbf`、`osm-xml`、`geojson` 和 `geojson-zip`。Open-Meteo 使用 `geocoding-json`，GeoNames 使用 `geonames-zip`。POI86 另支持 `csv` 和 `shapefile` |
| `url` 或 `path` | 填写实际数据文件直链或本地文件，两者选择其一。相对路径以清单所在目录为基准。POI86 下载说明页上的文件需先取得，再填写其 `path` 或实际文件 `url` |
| `layer`、`geometries` | 图层与需要的点、线、面。OSM 可用 `"layer": "all"` 一次提取八类。省略 `geometries` 时处理所选图层支持的全部几何类型 |
| `bbox` | Overpass 查询范围，格式为 `[西经度, 南纬度, 东经度, 北纬度]`，每项为数值 |
| `id_field` | 属性中的稳定要素编号。省略时读取要素 `id`，缺失时使用内容哈希 |
| `property_map` | 源字段到统一业务字段的映射，填写为 `{"统一字段名": "原始字段名"}`。例如 `{"name": "shapeName"}` |
| `country_code`、`level_field`、`code_field` | 国家代码提示，以及 GeoJSON 的级别、区划编码字段，后两项默认 `level` 和 `admin_code_cn` |
| `admin_level` | GeoJSON 行政级别缺失或无法识别时使用的默认级别，如 `province` |
| `crs` | POI86 原始坐标系，可填 `EPSG:4326` 等已知坐标系。Shapefile 可从 `.prj` 读取。高德 GCJ-02 数据请选用来源提供的 WGS 84 版本或坐标列 |
| `longitude_field`、`latitude_field` | POI86 CSV 的经纬度列。程序优先识别明确标为 WGS84 的经纬度列，普通列需填写 `crs` |
| `encoding` | POI86 CSV 或 Shapefile 的文本编码。Shapefile 可从 `.cpg` 读取 |
| `admin_tables` | 设为 `true` 并入库时，将中国行政面按级别写入 `public.jc_sheng`、`public.jc_shi`、`public.jc_xian` |
| `attribution`、`license` | 来源署名和许可 |

旧清单里的自定义 `table` 和 `tables` 可去掉，项目按上表选择目标表。下方两条清单记录分别导入 OSM 与 POI86 水系，填写实际文件路径后可保存为 `sources.json`。其他类型各添加一条配置。

```json
{
  "sources": [
    {
      "id": "osm-water",
      "provider": "osm",
      "format": "osm-pbf",
      "region": "liaocheng",
      "layer": "water",
      "path": "data/inputs/region.osm.pbf"
    },
    {
      "id": "poi86-water",
      "provider": "poi86",
      "format": "geojson",
      "region": "liaocheng",
      "layer": "water",
      "path": "data/inputs/poi86-water.geojson",
      "crs": "EPSG:4326"
    }
  ]
}
```

### 省、市、县行政区划基础表

`--save-admin-to-db` 使用项目 `.env` 的 PostgreSQL 连接，将中国行政区划面写入 `public.jc_sheng`、`public.jc_shi` 和 `public.jc_xian`。目标库需启用 PostGIS。缺少表时，程序以连接账号创建表、自增主键和空间索引。目标表已存在时，按 `shengcode`、`shicode`、`xiancode` 更新或插入，已有 `gid`、非空区划 ID 和省级业务表配置保留。建表和写入在同一事务内提交。

从 OSM 标签提取区划编码，将省级两位码、地市四位码统一补到六位。用区划编码关联上级省、市，优先使用当次采集的上级名称，也可从数据库现有记录读取。新记录的区划 ID 使用 `156` 加六位编码。缺少有效编码的行政面跳过并反馈数量。[OSM 中国行政区划编码](https://wiki.openstreetmap.org/wiki/Key:ref:admin:CN)

## 5. .env 配置项说明

在项目目录的 `.env` 中设置路径、下载参数和数据库连接。首次使用时可按下表创建 `.env`，每行填写一项 `变量名=值`。系统环境变量优先于 `.env`。

| 配置项 | 用途 |
|---|---|
| `DATAGEO_CACHE_DIR` | 网上下载的原始数据缓存目录，默认 `data/cache` |
| `DATAGEO_OUTPUT_DIR` | GeoJSON 输出目录，默认 `data/output` |
| `DATAGEO_INDEX_URL` | Geofabrik 区域目录地址 |
| `DATAGEO_PLANET_URL` | 全球 Planet PBF 地址 |
| `DATAGEO_TIMEOUT` | 连接和读取超时配置 |
| `DATAGEO_DB_HOST` | PostgreSQL 地址，默认 `127.0.0.1` |
| `DATAGEO_DB_PORT` | PostgreSQL 端口，默认 `5432` |
| `DATAGEO_DB_NAME` | 目标数据库名，入库时必填 |
| `DATAGEO_DB_USER` | 数据库用户，入库时必填 |
| `DATAGEO_DB_PASSWORD` | 数据库用户密码，填入本机 `.env` |
| `DATAGEO_DB_SCHEMA` | 八张统一图层表的 schema，默认 `datageo` |

在目标数据库中启用 PostGIS。首次运行时，入库账号需要有创建目标 schema 和成果表的权限，已有成果表时需要查询、插入和更新权限。[PostGIS 扩展说明](https://postgis.net/documentation/getting_started/)

```sql
CREATE EXTENSION IF NOT EXISTS postgis;
```

## 6. 运行示例

省略 `--layer` 时采集行政区划。可重复传入 `--layer` 选择多个图层，或用 `--layer all` 处理全部图层。`--geometry` 筛选点、线、面，`--level` 筛选行政区划级别。

```powershell
# 将路径替换为自己的数据源清单，默认导出 GeoJSON
datageo run --config .\sources.json

# 使用 .env 中的连接建立全部 11 张表
datageo init-db

# 单独备份道路表
datageo backup-db --layer road

# 自动备份道路表后清空其记录
datageo clear-db --layer road

# 只建立道路表或补齐它的新增字段
datageo init-db --layer road

# 备份并重建道路表
datageo reset-db --layer road

# 同时备份并重建道路表和铁路表
datageo reset-db --layer road --layer railway

# 备份并重建全部八张图层表
datageo reset-db

# 将清单中的所有来源按类型写入统一 jc_ 表
datageo run --config .\sources.json --save-to-db

# 只处理清单中的 poi86-water，在线地址会重新下载
datageo run --config .\sources.json --source poi86-water --refresh

# 查看地区 ID
datageo regions --parent asia

# 下载中国提取包，输出各级行政区划的点、线和面
datageo fetch --region china --country-code CN

# 采集中国提取包的行政区划和建筑
datageo fetch --region china --country-code CN --layer admin --layer building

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

# 从已有中国提取包导出国家级几何
datageo convert --input D:/osm/china-latest.osm.pbf --region china --level country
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
