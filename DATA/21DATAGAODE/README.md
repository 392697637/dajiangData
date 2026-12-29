# DATAGAODE · 高德

**整理日期** 2026-12-29

## 1. 项目简介

高德 POI 采集项目可独立运行，支持按行政区、中心点和半径或经纬度矩形采集兴趣点，结果可写入 PostGIS 或导出 GeoJSON。

## 2. 环境要求

- Python 3.10 或更高版本，以及可用的 pip。
- 用于入库的 PostgreSQL 数据库需启用 PostGIS。
- 采集 POI 时需有高德 Web 服务 Key。

## 3. 安装

以下 PowerShell 命令从仓库根目录执行。

```powershell
# 进入高德项目目录
cd DATA/21DATAGAODE

# 在项目目录下创建独立的 Python 虚拟环境
python -m venv .venv

# 在当前 PowerShell 会话中启用虚拟环境
.\.venv\Scripts\Activate.ps1

# 以可编辑模式安装项目及其依赖，并注册 datagaode 命令
python -m pip install -e .
```

## 4. 目录说明与项目架构

源码包位于 `src/datagaode/`，安装后的 `datagaode` 命令由 `pyproject.toml` 指向 `datagaode.main:main`。

```text
21DATAGAODE/                          # 高德 POI 采集项目根目录
├── .gitignore                      # 忽略本机配置、虚拟环境、日志和构建产物
├── pyproject.toml                  # 定义项目元数据、打包规则和启动入口
├── requirements.txt                # 列出可通过 pip 安装的运行依赖
├── README.md                       # 记录项目架构、安装和使用方法
├── .env                            # 本机数据库连接和高德 API Key
├── src/                            # 存放项目源码包
│   └── datagaode/                  # Python 导入的 datagaode 包
│       ├── __init__.py             # 标记可导入的项目包
│       ├── main.py                 # 解析参数并运行采集或查询任务
│       ├── config.py               # 加载数据库配置、API Key 和高德采集参数
│       ├── data/
│       │   └── regions.json        # 中国范围预设
│       └── core/                   # 高德 POI 采集、分类和入库逻辑
│           ├── __init__.py         # 标记可导入的业务子包
│           ├── base.py             # 封装 HTTP 请求、数据库连接和 POI 表写入
│           ├── crawler.py          # 读取行政区边界，查询、筛选、去重并分表入库
│           ├── geo.py              # 计算网格并生成高德接口所需的搜索范围
│           ├── regions.py          # 按行政区名称或编码查询边界
│           └── poi_types.py        # 读取和保存高德 POI 分类清单
├── tests/                          # 存放自动化测试
│   └── test_datagaode_cli.py       # 验证帮助输出和采集操作参数
├── data/                           # 存放静态样例数据，按需使用
├── output/                         # 保存导出的 GeoJSON
└── logs/                           # 保存高德采集进度和异常日志
```

| 文件 | 用途 |
|---|---|
| [main.py](src/datagaode/main.py) | 启动项目 |
| [core/poi_types.py](src/datagaode/core/poi_types.py) | 读取和保存 POI 分类 |
| [core/crawler.py](src/datagaode/core/crawler.py) | 读取区域边界、请求高德接口、筛选和入库 |
| [core/base.py](src/datagaode/core/base.py) | HTTP 请求、数据库连接和 POI 表写入 |
| [core/geo.py](src/datagaode/core/geo.py) | 划分网格和生成搜索范围 |
| [config.py](src/datagaode/config.py) | 加载数据库连接、API Key 和采集参数 |
| [requirements.txt](requirements.txt) | 运行依赖安装清单，可用 `python -m pip install -r requirements.txt` 单独安装 |
| [pyproject.toml](pyproject.toml) | 项目定义、打包规范和启动入口 |

## 5. .env 配置项说明

- 接口地址、数据库默认值、表名和采集参数在 Python 配置中维护。[项目配置](src/datagaode/config.py)。
- 在项目根目录的 `.env` 中填写下表变量，每行使用 `变量名=值` 格式。Git 忽略该文件。

数据库连接和 API Key 的优先级从高到低为项目环境变量、`.env`、`config.py` 默认值。

| 环境变量 | 用途 |
|---|---|
| `GAODE_DB_HOST` | 数据库主机 |
| `GAODE_DB_PORT` | 数据库端口 |
| `GAODE_DB_NAME` | 数据库名称 |
| `GAODE_DB_USER` | 数据库用户名 |
| `GAODE_DB_PASSWORD` | 数据库密码 |
| `GAODE_API_KEY` | 本项目 API Key |

```dotenv
GAODE_DB_HOST=127.0.0.1
GAODE_DB_PORT=5432
GAODE_DB_NAME=wrj_ky
GAODE_DB_USER=postgres
GAODE_DB_PASSWORD="你的数据库密码"
GAODE_API_KEY="你的高德 Web 服务 Key"
```

## 6. 运行示例

### 采集方式和参数

省略 `--action` 时采集 POI。按区县采集可用 `--region` 传入区县名称或编码。运行采集命令时需指定查询范围，全国查询可用 `--region 中国`。

- **行政区**用 `--region` 输入省、市、区县名称或行政区划编码。程序从 `jc_sheng`、`jc_shi`、`jc_xian` 读取边界。简称须唯一。同名时可使用上级地名或编码，例如 `郑州市中原区` 或 `410102`。全国范围支持 `中国`、`china` 和 `100000`。
- **周边**用 `--lat`、`--lng`、`--radius` 指定中心和半径。半径单位为米，默认 5000，最大 50000。
- **自定义矩形**用 `--bounds` 依次输入西侧经度、南侧纬度、东侧经度、北侧纬度。原来的四个边界选项仍可使用，须填全。高德请求使用 GCJ-02 坐标。 [高德坐标说明](https://lbs.amap.com/faq/advisory/others/39838)

每次选择一种范围。行政区和自定义矩形按连续矩形网格搜索，再按 POI ID 去重。区县网格默认 3 千米，省级默认 200 千米，市级、全国和自定义矩形默认 100 千米。使用 `--grid-size-km` 输入千米，或用 `--grid-size` 输入米，二者任选一个。

按区县采集时，程序从 `jc_xian` 读取区县范围，再检查同区县、关键词、分类和网格大小的入库结果及 `output/.poi-cache/`。命中即可入库或导出 GeoJSON，跳过高德请求。查询成功后的空结果也会缓存，失败的批次可重试。东昌府区支持名称、`371502` 和「聊城市东昌区」，以 `jc_xian.geom` 的外接矩形分网格，并按高德区划编码筛选。

所有查询方式都支持 `--keywords` 和 `--types`。关键词支持一个搜索词，`all` 或 `全部` 表示省略关键词。分类使用六位高德编码，可用逗号分隔多项。省略 `--types` 时使用项目配置中的默认分类。 [高德分类编码下载](https://lbs.amap.com/api/webservice/download)

### POI 分类说明

已配置 Key 时，程序优先从接口获取类型，失败后使用本地备用分类。未配置 Key 时，程序先查类型表，查不到时使用本地备用分类。终端显示分类来源和数量，详细的一级、二级分类写入运行日志。项目内使用的分类编码及名称见 [类型实现](src/datagaode/core/poi_types.py)。

### 输出方式

POI 默认写入 PostGIS。使用 `--export geojson` 可在 `output/` 目录生成 GeoJSON，也可用 `--output-geojson 文件名` 指定路径。GeoJSON 坐标保留高德返回的 GCJ-02，`metadata.coordinate_system` 标明坐标系。

| 采集方式 | 目标表 |
|---|---|
| 周边或矩形范围 | 配置中的 `db_table`，默认 `gis_poi_gd` |
| 全国范围 | `gis_poi_gd_china`，指定关键词时为 `gis_poi_gd_china_keywords` |
| 按行政区采集指定关键词 | `gis_poi_gd_<行政代码>_keywords`，例如 `gis_poi_gd_371502_keywords` |
| 按行政区采集且省略关键词 | `gis_poi_gd_<行政代码>`，例如 `gis_poi_gd_371502` |
| 保存类型列表 | 配置中的 `type_table`，默认 `gis_poi_type_gd` |

POI 默认入库，保存名称、分类、地址、经纬度、空间点位（`geom`）、原始接口数据（`raw_data`）和采集信息（`metadata`）。类型表保存分类编码、名称、上级编码和层级。

非空批次成功后，程序在同一事务内重建 POI 表并写入本次结果。区划和关键词模式相同的任务共用目标表，分类筛选的结果也会替换对应表。采集或写入失败会保留原表。

### 日志和限流

终端显示各网格采集数量、去重后的总数和输出位置。运行日志写入 `logs/crawler_YYYYMMDD.log`。请求默认超时 30 秒，每次发送前等待 1 秒。可在项目配置中调整 `request_delay`。遇到 `CUQPS_HAS_EXCEEDED_THE_LIMIT` 时递增等待并重试。日志提示「结果可能截断」时，可用 `--grid-size-km 2` 缩小网格复查。

高德地点搜索对同组请求参数最多返回 200 条。达到上限时程序会提示可能截断，密集区域可缩小网格或半径，或指定更细的分类。 [高德地点搜索文档](https://lbs.amap.com/api/webservice/guide/api-advanced/newpoisearch)

### 调用示例

#### 查看参数

```powershell
datagaode --help
```

#### 按区县采集

```powershell
# 聊城市东昌府区，已有同条件结果时直接复用
datagaode --region "聊城市东昌府区"

# 单进程按关键词试跑东昌府区，使用 3 千米网格并入库
datagaode --region "聊城市东昌府区" --keywords "学校" --types 141200 --grid-size-km 3

# 按区县编码查询医疗类 POI，导出 GeoJSON
datagaode --region 410102 --types 090000 --export geojson

# 手动指定 1 千米网格和输出文件名
datagaode --region 410102 --grid-size-km 1 --types 141200 --output-geojson "中原区学校.geojson"
```

#### 按市、省或全国采集

```powershell
# 省名、网格和关键词，默认入库
datagaode --region "河南省" --grid-size-km 10 --keywords "学校"

# 市名和分类编码，自动命名 GeoJSON
datagaode --region "郑州市" --grid-size-km 5 --types 090000 --export geojson

# 指定全国范围和分类编码，默认按 100 千米网格入库
datagaode --region "中国" --types "141200,090000" --export db
```

#### 按中心点和半径查询

```powershell
datagaode --lat 34.72 --lng 113.62 --radius 1000 --keywords "学校"
datagaode --lat 34.72 --lng 113.62 --radius 5000 --types 090000 --output-geojson "附近医疗.geojson"
```

#### 按自定义矩形采集

```powershell
# 郑州高新区示例矩形，经纬度为近似范围
datagaode --bounds 113.56 34.70 113.66 34.78 --grid-size-km 2 --types 141200 --export geojson

# 四个原有边界参数
datagaode --lat-min 34.65 --lat-max 34.80 --lng-min 113.55 --lng-max 113.75 --keywords "医院"
```

#### 查询和保存 POI 类型

```powershell
# 查询分类列表
datagaode --action poitype

# 查询分类列表并入库
datagaode --action poitype --export db
```

## 7. 测试命令

在项目根目录安装测试依赖并运行 pytest。

```powershell
# 以可编辑模式安装项目，并安装 test 依赖组中的 pytest
python -m pip install -e ".[test]"

# 使用当前 Python 环境运行 tests/ 目录中的测试
python -m pytest
```
