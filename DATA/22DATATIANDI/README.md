# DATATIANDI · 天地图

**整理日期** 2026-12-29

## 1. 项目简介

天地图 POI 采集项目可独立运行，支持按行政区、中心点和半径或经纬度矩形搜索兴趣点，结果可写入 PostGIS 或导出 GeoJSON。

## 2. 环境要求

- Python 3.10 或更高版本，以及可用的 pip。
- 用于入库的 PostgreSQL 数据库需启用 PostGIS。
- 采集 POI 时需有天地图搜索服务 Key。

## 3. 安装

以下 PowerShell 命令从仓库根目录执行。

```powershell
# 进入天地图项目目录
cd DATA/22DATATIANDI

# 在项目目录下创建独立的 Python 虚拟环境
python -m venv .venv

# 在当前 PowerShell 会话中启用虚拟环境
.\.venv\Scripts\Activate.ps1

# 以可编辑模式安装项目及其依赖，并注册 datatiandi 命令
python -m pip install -e .
```

## 4. 目录说明与项目架构

源码包位于 `src/datatiandi/`，安装后的 `datatiandi` 命令由 `pyproject.toml` 指向 `datatiandi.main:main`。

```text
22DATATIANDI/                         # 天地图 POI 采集项目根目录
├── .gitignore                      # 忽略本机配置、虚拟环境、日志和构建产物
├── pyproject.toml                  # 定义项目元数据、打包规则和启动入口
├── requirements.txt                # 列出可通过 pip 安装的运行依赖
├── README.md                       # 记录项目架构、安装和使用方法
├── .env                            # 本机数据库连接和天地图 API Key
├── src/                            # 存放项目源码包
│   └── datatiandi/                 # Python 导入的 datatiandi 包
│       ├── __init__.py             # 标记可导入的项目包
│       ├── main.py                 # 解析参数并运行采集或查询任务
│       ├── config.py               # 加载数据库配置、API Key 和天地图采集参数
│       ├── data/
│       │   └── regions.json        # 中国范围预设
│       └── core/                   # 天地图 POI 采集、分类和入库逻辑
│           ├── __init__.py         # 标记可导入的业务子包
│           ├── base.py             # 封装 HTTP 请求、GeoJSON 文件输出和 POI 表写入
│           ├── crawler.py          # 请求天地图接口，合并、去重并入库
│           ├── geo.py              # 计算网格并生成天地图接口所需的搜索范围
│           ├── regions.py          # 按行政区名称或编码查询边界
│           └── poi_types.py        # 读取和保存天地图 POI 分类清单
├── tests/                          # 存放自动化测试
│   └── test_datatiandi_cli.py      # 验证帮助输出和采集操作参数
├── data/
│   └── output/                     # 保存导出的 GeoJSON
└── logs/                           # 保存天地图采集进度和异常日志
```

| 文件 | 用途 |
|---|---|
| [main.py](src/datatiandi/main.py) | 启动项目 |
| [core/poi_types.py](src/datatiandi/core/poi_types.py) | 读取和保存 POI 分类 |
| [core/crawler.py](src/datatiandi/core/crawler.py) | 请求天地图搜索接口、合并结果和入库 |
| [core/base.py](src/datatiandi/core/base.py) | HTTP 请求、文件输出和 POI 表写入 |
| [core/geo.py](src/datatiandi/core/geo.py) | 划分网格和生成搜索范围 |
| [config.py](src/datatiandi/config.py) | 加载数据库连接、API Key 和采集参数 |
| [requirements.txt](requirements.txt) | 运行依赖安装清单，可用 `python -m pip install -r requirements.txt` 单独安装 |
| [pyproject.toml](pyproject.toml) | 项目定义、打包规范和启动入口 |

## 5. .env 配置项说明

- 接口地址、数据库默认值、表名和采集参数在 Python 配置中维护。[项目配置](src/datatiandi/config.py)。
- 在项目根目录的 `.env` 中填写下表变量，每行使用 `变量名=值` 格式。Git 忽略该文件。

数据库连接和 API Key 的优先级从高到低为项目环境变量、`.env`、`config.py` 默认值。

| 环境变量 | 用途 |
|---|---|
| `TIANDI_DB_HOST` | 数据库主机 |
| `TIANDI_DB_PORT` | 数据库端口 |
| `TIANDI_DB_NAME` | 数据库名称 |
| `TIANDI_DB_USER` | 数据库用户名 |
| `TIANDI_DB_PASSWORD` | 数据库密码 |
| `TIANDI_API_KEY` | 天地图搜索接口 Key |
| `TIANDI_PROJECT_ID` | 未传入命令行参数时使用的项目 ID |

```dotenv
TIANDI_DB_HOST=127.0.0.1
TIANDI_DB_PORT=5432
TIANDI_DB_NAME=wrj_ky
TIANDI_DB_USER=postgres
TIANDI_DB_PASSWORD="你的数据库密码"
TIANDI_API_KEY="你的天地图搜索服务 Key"
TIANDI_PROJECT_ID="2c95908e958f3b75019593551f520126"
```

本项目调用天地图 V2.0 搜索接口。遇到 `301012` 或浏览器端权限提示时，检查当前 Key 是否具备搜索服务权限。

## 6. 运行示例

### 采集方式和参数

省略 `--action` 时采集 POI。按区县采集可用 `--region` 传入区县名称或编码。运行采集命令时需指定查询范围，全国查询可用 `--region 中国`、`--region china` 或 `--region 100000`。

- **行政区**用 `--region` 输入省、市、区县名称或行政区划编码。程序从 `jc_sheng`、`jc_shi`、`jc_xian` 读取边界。同名时可使用上级地名或编码，例如 `郑州市中原区` 或 `410102`。
- **周边**用 `--lat`、`--lng` 和 `--radius` 指定中心和半径。半径单位为米，默认 5000。
- **自定义矩形**用 `--bounds` 依次输入西侧经度、南侧纬度、东侧经度和北侧纬度。也可沿用四个边界选项，四项须填全。

行政区和自定义矩形按连续网格采集。区县网格默认 2 千米，省级默认 200 千米，市级、全国和自定义矩形默认 100 千米。可用 `--grid-size-km`（千米）或 `--grid-size`（米）指定目标边长。程序按外接矩形的南北、东西距离计算行列数，再均分整个矩形。东昌府区按 2 千米划分为 25 行 × 26 列，共 650 个网格。

区县边界从 `jc_xian.geom` 读取。东昌府区可输入「聊城市东昌府区」、「聊城市东昌区」或 `371502`。每次采集都请求天地图搜索接口。

用 `--keywords` 传搜索词，或用 `--types "学校,医院"` 逐个按类别名称搜索。`--keywords all` 或 `--keywords 全部` 会把分类清单的一、二级名称逐个作为搜索词。传天地图六位分类编码时，需同时传 `--keywords`，例如 `--keywords "大专院校" --types 160105`。省略关键词和分类时搜索 `学校`。

每个网格先走多边形搜索，成功但无结果时使用同范围的视野搜索。导出 GeoJSON 时按 POI 标识去重。分页起始位置最大为 300，默认每页 100 条，连续满页时每个网格、每个关键词最多取 400 条。

东昌府区采集「学校」可先试 `--grid-size-km 3`，按当前边界计算为 289 个网格。日志出现「结果可能截断」时，可改用 2 千米复查。仍有提示时可试 1 千米，网格数增至 2,550 个。

### POI 分类说明

程序优先读取数据库中的类型表，查不到时使用本地备用分类。终端显示分类来源和数量，详细分类写入运行日志。项目内使用的分类名称见 [类型实现](src/datatiandi/core/poi_types.py)。

### 输出方式

POI 默认写入 PostgreSQL（PostGIS）。用 `--export geojson` 在 `data/output/` 下自动生成文件名。`--output-geojson 文件名` 支持相对于 `data/output/` 的路径和绝对路径。GeoJSON 使用天地图返回的经纬度。

| 操作 | 目标表 |
|---|---|
| 采集 POI | `gis_poi_td_<项目ID>`，项目 ID 由 `--project-id`、区县项目映射或 `TIANDI_PROJECT_ID` 提供 |
| 保存类型列表 | 配置中的 `type_table`，默认 `gis_poi_type_td` |

POI 默认入库，保存名称、分类、地址、经纬度、空间点位（`geom`）、原始接口数据（`raw_data`）和采集信息（`metadata`）。类型表保存分类编码、名称、上级编码和层级。

采集结果入库时，程序先确保目标表存在，再在同一事务中逐条插入。目标表里有同名 POI 就跳过，名称按原文精确比较。缺少名称时按来源和原始数据去重。终端显示本次新增的条数，写入失败时回滚整批。保存类型列表会重建分类表。

### 日志

终端显示采集进度、去重后的总数和入库条数。运行日志写入本项目的 `logs/crawler_YYYYMMDD.log`。请求默认超时为 30 秒，间隔为 0.2 秒。

### 调用示例

#### 查看参数

```powershell
datatiandi --help
```

#### 按区县采集

```powershell
# 从天地图采集聊城市东昌府区 POI 并入库
datatiandi --region "聊城市东昌府区"

# 东昌府区自动使用项目 ID d10326d5a9894cd6b8b5bd365a103394
datatiandi --region "聊城市东昌府区" --export db

# 按区县名称查询学校，使用默认 2 千米网格并入库
datatiandi --region "郑州市中原区" --keywords "学校"

# 按区县编码查询学校和医院，导出 GeoJSON
datatiandi --region 410102 --types "学校,医院" --export geojson

# 手动指定 1 千米网格和输出文件名
datatiandi --region 410102 --grid-size-km 1 --keywords "公园" --output-geojson "中原区公园.geojson"
```

#### 按市、省或全国采集

```powershell
datatiandi --region "河南省" --grid-size-km 10 --keywords "学校"
datatiandi --region "郑州市" --grid-size-km 5 --types "学校,公园" --export geojson
datatiandi --region "郑州市" --grid-size-km 5 --keywords all --export geojson
datatiandi --region "中国" --grid-size-km 100 --keywords "公园" --export db

# 命令行项目 ID 优先于 TIANDI_PROJECT_ID，写入 gis_poi_td_demo_project
datatiandi --region "郑州市" --keywords "学校" --project-id demo_project
```

#### 按中心点和半径查询

```powershell
datatiandi --lat 34.72 --lng 113.62 --radius 1000 --keywords "学校" --export geojson
datatiandi --lat 34.72 --lng 113.62 --radius 5000 --keywords "大专院校" --types 160105
```

#### 按自定义矩形采集

```powershell
datatiandi --bounds 113.55 34.65 113.75 34.80 --grid-size-km 2 --keywords "学校" --export geojson
datatiandi --lat-min 34.65 --lat-max 34.80 --lng-min 113.55 --lng-max 113.75 --keywords "公园"
```

#### 查询和保存 POI 类型

```powershell
# 查询分类列表
datatiandi --action poitype

# 查询分类列表并入库
datatiandi --action poitype --export db
```

## 7. 测试命令

在项目根目录安装测试依赖并运行 pytest。

```powershell
# 以可编辑模式安装项目，并安装 test 依赖组中的 pytest
python -m pip install -e ".[test]"

# 使用当前 Python 环境运行 tests/ 目录中的测试
python -m pytest
```
