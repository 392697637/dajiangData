# DATADAJIANG · 大疆

**整理日期** 2026-12-29

## 1. 项目简介

本项目独立采集大疆地图上的无人机飞行限制区域，支持按行政区分网格批量采集，以及按中心坐标和半径查询周边区域。

## 2. 环境要求

- Python 3.10 或更高版本，以及可用的 pip。
- 用于入库的 PostgreSQL 数据库需启用 PostGIS。

## 3. 安装

以下 PowerShell 命令从仓库根目录执行。

```powershell
# 进入大疆项目目录
cd DATA/11DATADAJIANG

# 在项目目录下创建独立的 Python 虚拟环境
python -m venv .venv

# 在当前 PowerShell 会话中启用虚拟环境
.\.venv\Scripts\Activate.ps1

# 以可编辑模式安装项目及其依赖，并注册 datadajiang 命令
python -m pip install -e .
```

## 4. 目录说明与项目架构

源码包位于 `src/datadajiang/`，安装后的 `datadajiang` 命令由 `pyproject.toml` 指向 `datadajiang.main:main`。

```text
11DATADAJIANG/                        # 大疆禁飞区采集项目根目录
├── .gitignore                      # 忽略本机配置、虚拟环境、日志和构建产物
├── pyproject.toml                  # 定义项目元数据、打包规则和启动入口
├── requirements.txt                # 列出可通过 pip 安装的运行依赖
├── README.md                       # 记录项目架构、安装和使用方法
├── .env                            # 本机数据库连接
├── src/                            # 存放项目源码包
│   └── datadajiang/                # Python 导入的 datadajiang 包
│       ├── __init__.py             # 标记可导入的项目包
│       ├── main.py                 # 解析参数并运行采集或查询任务
│       ├── config.py               # 加载数据库配置、预设区域和大疆接口参数
│       ├── data/                   # 随采集程序分发的静态数据
│       │   └── regions.json        # 区域预设的经纬度范围
│       └── core/                   # 禁飞区采集、几何处理和入库逻辑
│           ├── __init__.py         # 标记可导入的业务子包
│           ├── base.py             # 封装 HTTP 请求和数据库连接
│           ├── crawler.py          # 调用大疆接口、编排网格查询并按编号去重
│           ├── geo.py              # 划分网格、计算查询范围和构造禁飞区几何
│           └── storage.py          # 查询行政区边界，用事务替换禁飞区数据
├── tests/                          # 存放自动化测试
│   ├── test_datadajiang_cli.py     # 验证帮助输出和行政区参数
│   └── test_crawler_workflow.py    # 检查单点查询、网格去重和失败处理
├── data/                           # 存放静态样例数据，按需使用
├── output/                         # 保存导出的 GeoJSON，首次写入时创建
└── logs/                           # 保存大疆采集进度和异常日志
```

| 文件 | 用途 |
|---|---|
| [main.py](src/datadajiang/main.py) | 解析参数并启动采集 |
| [config.py](src/datadajiang/config.py) | 加载配置 |
| [core/crawler.py](src/datadajiang/core/crawler.py) | 查询大疆接口、编排批量采集和去重 |
| [core/base.py](src/datadajiang/core/base.py) | HTTP 请求和数据库连接 |
| [core/geo.py](src/datadajiang/core/geo.py) | 网格划分和禁飞区几何构造 |
| [core/storage.py](src/datadajiang/core/storage.py) | 查找区域边界和原子更新目标表 |
| [requirements.txt](requirements.txt) | 运行依赖安装清单，可用 `python -m pip install -r requirements.txt` 单独安装 |
| [pyproject.toml](pyproject.toml) | 项目定义、打包规范和启动入口 |

## 5. .env 配置项说明

在项目根目录的 `.env` 中填写下表变量，每行使用 `变量名=值` 格式。Git 忽略该文件。

程序对每个字段按「大疆环境变量 → `.env` → 代码默认值」的顺序取值。采集接口、默认无人机型号及入库表名在 Python 配置中维护。[config.py](src/datadajiang/config.py)

| 环境变量 | 用途 |
|---|---|
| `DAJIANG_DB_HOST` | 数据库主机 |
| `DAJIANG_DB_PORT` | 数据库端口 |
| `DAJIANG_DB_NAME` | 数据库名称 |
| `DAJIANG_DB_USER` | 用户名 |
| `DAJIANG_DB_PASSWORD` | 密码 |

```dotenv
DAJIANG_DB_HOST=127.0.0.1
DAJIANG_DB_PORT=5432
DAJIANG_DB_NAME=wrj_ky
DAJIANG_DB_USER=postgres
DAJIANG_DB_PASSWORD="你的数据库密码"
```

## 6. 运行示例

### 运行流程

- **行政区采集**通过 `--region` 指定地名或区划编码，从 `jc_sheng`、`jc_shi`、`jc_xian` 查找省、市、县边界。简称须唯一匹配，同名时可用上级地名或区划编码。省略范围参数时采集中国。中国预设取自 DataV `areas_v3` 国家边界的外接矩形，导出 GeoJSON 时可直接使用预设。[区域配置](src/datadajiang/data/regions.json)
- **中心点查询**使用 `--lat`、`--lng` 和 `--radius` 指定中心点与半径。半径单位为米，程序将其换算成一个矩形请求。
- **自定义范围**通过 `--bounds WEST SOUTH EAST NORTH` 依次指定西侧经度、南侧纬度、东侧经度和北侧纬度。

行政区和自定义范围都按共享边界的连续矩形分块。默认网格边长为 100 千米，可用 `--grid-size` 调整。全国采集建议使用默认值，局部范围可用 10 千米分块，1 千米适合复查小范围。网格大小控制单次请求范围，几何坐标由大疆接口返回。

三种方式都可用 `--levels` 按大疆飞行限制级别筛选。支持编码或完整名称，多项用逗号分隔，例如 `--levels 0,8` 或 `--levels "机场禁飞区,军事管理区"`。[级别配置](src/datadajiang/config.py)

### 成果

默认使用 `--export db`，目标库需启用 PostGIS。三种查询得到非空结果后，程序在同一事务中重建目标表 `wrj_jfq_dj` 并写入本批数据。网格查询失败时整批退出，建表或写入失败时回滚。记录包含名称、类型、级别、可用的行政区信息和空间范围（`geom`）。点要素入库时保留属性，`geom` 留空。

使用 `--export geojson` 时，程序在项目的 `output/` 目录按采集方式和时间自动命名。也可用 `--output-geojson 文件名.geojson` 选择 GeoJSON 并指定文件名，相对路径以 `output/` 为基准。全部网格成功后才写入文件，成功查询得到空结果时会写入空 GeoJSON 要素集合。

终端显示批量采集的成功与失败网格数、去重前后条数和入库数量。运行日志位于本项目的 `logs/crawler_YYYYMMDD.log`。

### 调用示例

运行 `datadajiang --help` 可查看参数、默认值和限制级别。以下命令按需任选一条。每次成功入库且结果非空时，本次结果会替换 `wrj_jfq_dj`。

#### 全国采集

```powershell
# 默认按 100 千米网格采集全国并入库
datadajiang
datadajiang --region "中国" --grid-size 100
datadajiang --region "中国" --grid-size 100 --export db

# 按 0（机场禁飞区）和 8（军事管理区）请求全国数据，默认入库
datadajiang --region "中国" --levels "0,8"

# 全国采集，分别使用自动文件名和指定文件名
datadajiang --export geojson
datadajiang --output-geojson "中国禁飞区.geojson"
```

#### 按行政区采集

```powershell
# 省全名及级别编码，默认入库
datadajiang --region "河南省" --grid-size 50 --levels "0,8"

# 市全名，自动命名 GeoJSON
datadajiang --region "郑州市" --grid-size 10 --export geojson

# 上级城市加区县名，指定文件名
datadajiang --region "郑州市中原区" --grid-size 5 --output-geojson "中原区.geojson"

# 区划编码及级别名称
datadajiang --region 410102 --grid-size 5 --levels "机场禁飞区,军事管理区" --export geojson
```

#### 按中心点和半径查询

```powershell
# 中心点和 5000 米半径，默认入库
datadajiang --lat 34.72 --lng 113.62 --radius 5000

# 自动命名 GeoJSON
datadajiang --lat 34.72 --lng 113.62 --radius 5000 --export geojson

# 指定无人机机型和文件名
datadajiang --lat 34.72 --lng 113.62 --radius 5000 --drone dji-mavic-3 --output-geojson "郑州周边.geojson"
```

#### 按自定义矩形采集

```powershell
# 范围按西侧经度、南侧纬度、东侧经度、北侧纬度输入，明确写入数据库
datadajiang --bounds 113.50 34.60 113.80 34.90 --grid-size 10 --export db

# 筛选限制级别，自动命名 GeoJSON
datadajiang --bounds 113.50 34.60 113.80 34.90 --grid-size 10 --levels "0,8" --export geojson

# 指定输出模式和文件名
datadajiang --bounds 113.50 34.60 113.80 34.90 --grid-size 5 --export geojson --output-geojson "郑州范围.geojson"
```

#### 参数组合

- 每次选择一种查询范围。`--region`、`--bounds` 与中心点参数 `--lat`、`--lng`、`--radius` 分属三种方式。
- `--grid-size` 用于行政区和自定义矩形。中心点模式的范围由 `--radius` 控制。只传部分中心点参数时，其余值取默认纬度 `34.72`、经度 `113.62` 和半径 `50` 米。
- `--levels` 和 `--drone` 可用于三种查询方式。多项限制级别用英文逗号分隔，支持编码、名称或混合输入，例如 `--levels "0,军事管理区"`。
- `--output-geojson` 自带 GeoJSON 导出模式，可选文件名，也可与 `--export geojson` 同用。选择 `--export db` 时只写入数据库。旧选项 `--save-dji-to-db` 和 `--no-save-dji-to-db` 分别对应 `--export db` 和 `--export geojson`。

## 7. 测试命令

在项目根目录安装测试依赖并运行 pytest。

```powershell
# 以可编辑模式安装项目，并安装 test 依赖组中的 pytest
python -m pip install -e ".[test]"

# 使用当前 Python 环境运行 tests/ 目录中的测试
python -m pytest
```
