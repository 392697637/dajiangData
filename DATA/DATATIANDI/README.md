# DATATIANDI · 天地图

**整理日期** 2026-12-02

## 1. 项目简介

天地图 POI 采集项目可独立运行，支持按省、市或经纬度矩形搜索公园、学校等兴趣点。

## 2. 环境要求

- Python 3.10 或更高版本，以及可用的 pip。
- 用于入库的 PostgreSQL 数据库需启用 PostGIS。
- 采集 POI 时需有天地图搜索服务 Key。

## 3. 安装

以下 PowerShell 命令从仓库根目录执行。

```powershell
# 进入天地图项目目录
cd DATA/DATATIANDI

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
DATATIANDI/                         # 天地图 POI 采集项目根目录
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
│       └── core/                   # 天地图 POI 采集、分类和入库逻辑
│           ├── __init__.py         # 标记可导入的业务子包
│           ├── base.py             # 封装 HTTP 请求、区域边界查询和 POI 表写入
│           ├── crawler.py          # 请求天地图接口，合并、去重并入库
│           ├── geo.py              # 计算网格并生成天地图接口所需的搜索范围
│           └── poi_types.py        # 读取和保存天地图 POI 分类清单
├── tests/                          # 存放自动化测试
│   └── test_datatiandi_cli.py      # 验证帮助输出和采集操作参数
├── data/                           # 存放静态样例数据，按需使用
└── logs/                           # 保存天地图采集进度和异常日志
```

| 文件 | 用途 |
|---|---|
| [main.py](src/datatiandi/main.py) | 启动项目 |
| [core/poi_types.py](src/datatiandi/core/poi_types.py) | 读取和保存 POI 分类 |
| [core/crawler.py](src/datatiandi/core/crawler.py) | 请求天地图搜索接口、合并结果和入库 |
| [core/base.py](src/datatiandi/core/base.py) | HTTP 请求、读取省市边界和 POI 表写入 |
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

```dotenv
TIANDI_DB_HOST=127.0.0.1
TIANDI_DB_PORT=5432
TIANDI_DB_NAME=wrj_ky
TIANDI_DB_USER=postgres
TIANDI_DB_PASSWORD="你的数据库密码"
TIANDI_API_KEY="你的天地图搜索服务 Key"
```

本项目调用天地图 V2.0 搜索接口。遇到 `301012` 或浏览器端权限提示时，检查当前 Key 是否具备搜索服务权限。

## 6. 运行示例

### 采集方式和参数

省略 `--action` 时默认采集 POI。

按区域采集时，程序优先读取数据库边界范围，再将其划分为矩形网格。省、市默认网格分别为 200000、100000 米，可通过 `--grid-size` 调整。采集范围按矩形网格计算，边缘网格可能覆盖邻近区域。

使用 `all` 或 `全部` 时，程序从类型列表提取一级、二级类型名称，去重后逐个搜索。搜索请求数量随类型数和网格数增加。省略关键词时使用项目默认搜索词 `POI`。每个搜索范围先尝试多边形搜索，无结果时再按矩形视野（`mapBound`）搜索，结果按天地图 POI 标识 `hotPointID` 去重。

- `--region` 填写省或市的名称，可配合 `--grid-size` 设置网格边长，单位为米。
- `--lat-min`、`--lat-max`、`--lng-min`、`--lng-max` 指定经纬度矩形，四项须填全，与 `--region` 二选一。
- `--keywords` 填写关键词，如 `公园`。

### POI 分类说明

程序优先读取数据库中的类型表，查不到时使用本地备用分类。终端显示分类来源和数量，详细分类写入运行日志。项目内使用的分类名称见 [类型实现](src/datatiandi/core/poi_types.py)。

### 入库表

目标库需启用 PostGIS。程序查找本项目数据库连接中的省级表 `jc_sheng` 和市级表 `jc_shi`，也可使用配置中的预设区域范围。

| 操作 | 目标表 |
|---|---|
| 按行政区或矩形采集 POI | 配置中的 `db_table`，默认 `gis_poi_td` |
| 保存类型列表 | 配置中的 `type_table`，默认 `gis_poi_type_td` |

POI 默认入库，保存名称、分类、地址、经纬度、空间点位（`geom`）、原始接口数据（`raw_data`）和采集信息（`metadata`）。类型表保存分类编码、名称、上级编码和层级。

采集到数据并入库时，程序删除并重建目标表。不同区域和关键词共用配置中的 POI 目标表。保存类型列表也会重建类型表。

### 日志

终端显示采集进度、去重后的总数和入库条数。运行日志写入本项目的 `logs/crawler_YYYYMMDD.log`。请求默认超时为 30 秒，间隔为 0.2 秒。

### 调用示例

#### 查看参数

```powershell
datatiandi --help
```

#### 采集 POI

```powershell
# 郑州市范围内的公园
datatiandi --action poidata --region "郑州市" --grid-size 50000 --keywords "公园"

# 郑州市指定矩形范围内的公园
datatiandi --action poidata --lat-min 34.65 --lat-max 34.80 --lng-min 113.55 --lng-max 113.75 --keywords "公园"

# 按类型名称搜索郑州市范围
datatiandi --action poidata --region "郑州市" --grid-size 50000 --keywords "all"
```

#### 查询和保存 POI 类型

```powershell
# 查询分类列表
datatiandi --action poitype

# 查询分类列表并入库
datatiandi --action poitype --save-poi-to-db
```

## 7. 测试命令

在项目根目录安装测试依赖并运行 pytest。

```powershell
# 以可编辑模式安装项目，并安装 test 依赖组中的 pytest
python -m pip install -e ".[test]"

# 使用当前 Python 环境运行 tests/ 目录中的测试
python -m pytest
```
