# DATAGAODE · 高德

**整理日期** 2026-12-02

## 1. 项目简介

高德 POI 采集项目可独立运行，支持按省、市、区县或经纬度矩形采集学校、医院等兴趣点。

## 2. 环境要求

- Python 3.10 或更高版本，以及可用的 pip。
- 用于入库的 PostgreSQL 数据库需启用 PostGIS。
- 采集 POI 时需有高德 Web 服务 Key。

## 3. 安装

以下 PowerShell 命令从仓库根目录执行。

```powershell
# 进入高德项目目录
cd DATA/DATAGAODE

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
DATAGAODE/                          # 高德 POI 采集项目根目录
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
│       └── core/                   # 高德 POI 采集、分类和入库逻辑
│           ├── __init__.py         # 标记可导入的业务子包
│           ├── base.py             # 封装 HTTP 请求、数据库连接和 POI 表写入
│           ├── crawler.py          # 读取行政区边界，查询、筛选、去重并分表入库
│           ├── geo.py              # 计算网格并生成高德接口所需的搜索范围
│           └── poi_types.py        # 读取和保存高德 POI 分类清单
├── tests/                          # 存放自动化测试
│   └── test_datagaode_cli.py       # 验证帮助输出和采集操作参数
├── data/                           # 存放静态样例数据，按需使用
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

省略 `--action` 时默认采集 POI。

按区域采集时，程序读取边界范围并分块搜索，再按返回的行政区信息筛选、按高德 POI ID 去重。区县优先用行政代码匹配，返回记录缺少行政代码时用区县名称匹配。省、市、区县默认网格大小分别为 200000、100000、50000 米，可通过 `--grid-size` 调整。用 `all` 或 `全部` 清除关键词条件后，仍按 `AMAP_CONFIG["poi_types"]` 中的分类代码查询。

- `--region` 填写行政区名称，可配合 `--grid-size` 设置网格边长，单位为米。
- `--lat-min`、`--lat-max`、`--lng-min`、`--lng-max` 指定经纬度矩形，四项须填全，与 `--region` 二选一。
- `--keywords` 填写关键词，如 `学校`。

### POI 分类说明

已配置 Key 时，程序优先从接口获取类型，失败后使用本地备用分类。未配置 Key 时，程序先查类型表，查不到时使用本地备用分类。终端显示分类来源和数量，详细的一级、二级分类写入运行日志。项目内使用的分类编码及名称见 [类型实现](src/datagaode/core/poi_types.py)。

### 入库表

目标库需启用 PostGIS。程序查找本项目数据库连接中的省级表 `jc_sheng`、市级表 `jc_shi` 和区县表 `jc_xian`，也可使用配置中的预设区域范围。按东昌府区采集时，`jc_xian` 中应有 `xianname = '东昌府区'`、行政代码为 `371502` 的边界记录。

| 采集方式 | 目标表 |
|---|---|
| 矩形范围 | 配置中的 `db_table`，默认 `gis_poi_gd` |
| 按行政区采集指定关键词 | `gis_poi_gd_<行政代码>_keywords`，例如 `gis_poi_gd_371502_keywords` |
| 按行政区采集全部配置类型 | `gis_poi_gd_<行政代码>`，例如 `gis_poi_gd_371502` |
| 保存类型列表 | 配置中的 `type_table`，默认 `gis_poi_type_gd` |

POI 默认入库，保存名称、分类、地址、经纬度、空间点位（`geom`）、原始接口数据（`raw_data`）和采集信息（`metadata`）。类型表保存分类编码、名称、上级编码和层级。

采集到数据并入库时，程序删除并重建目标表。同一行政区的不同关键词使用同一张 `_keywords` 表。保存类型列表也会重建类型表。

### 日志和限流

终端显示各网格采集数量、去重后的总数、耗时和入库表。运行日志写入本项目的 `logs/crawler_YYYYMMDD.log`。请求默认超时为 30 秒，间隔为 0.2 秒。遇到 `CUQPS_HAS_EXCEEDED_THE_LIMIT` 时按递增间隔等待，并记录限流情况。

### 调用示例

#### 查看参数

```powershell
datagaode --help
```

#### 采集 POI

```powershell
# 郑州市的学校
datagaode --action poidata --region "郑州市" --grid-size 50000 --keywords "学校"

# 聊城市东昌府区的学校
datagaode --action poidata --region "东昌府区" --grid-size 50000 --keywords "学校"

# 聊城市东昌府区的全部配置类型
datagaode --action poidata --region "东昌府区" --grid-size 50000 --keywords "all"

# 河南省的全部配置类型
datagaode --action poidata --region "河南省" --grid-size 200000 --keywords "all"

# 郑州市指定矩形内的医院
datagaode --action poidata --lat-min 34.65 --lat-max 34.80 --lng-min 113.55 --lng-max 113.75 --keywords "医院"

# 郑州高新区示例矩形内的全部配置类型，经纬度为近似范围
datagaode --action poidata --lat-min 34.70 --lat-max 34.78 --lng-min 113.56 --lng-max 113.66 --keywords "all"
```

#### 查询和保存 POI 类型

```powershell
# 查询分类列表
datagaode --action poitype

# 查询分类列表并入库
datagaode --action poitype --save-poi-to-db
```

## 7. 测试命令

在项目根目录安装测试依赖并运行 pytest。

```powershell
# 以可编辑模式安装项目，并安装 test 依赖组中的 pytest
python -m pip install -e ".[test]"

# 使用当前 Python 环境运行 tests/ 目录中的测试
python -m pytest
```
