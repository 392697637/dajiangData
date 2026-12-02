# DATADAJIANG · 大疆

**整理日期** 2026-12-02

## 1. 项目简介

本项目独立采集大疆地图上的无人机飞行限制区域，支持按行政区分网格批量采集，以及按中心坐标和半径查询周边区域。

## 2. 环境要求

- Python 3.10 或更高版本，以及可用的 pip。
- 用于入库的 PostgreSQL 数据库需启用 PostGIS。

## 3. 安装

以下 PowerShell 命令从仓库根目录执行。

```powershell
# 进入大疆项目目录
cd DATA/DATADAJIANG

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
DATADAJIANG/                        # 大疆禁飞区采集项目根目录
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
│       └── core/                   # 禁飞区采集、几何处理和入库逻辑
│           ├── __init__.py         # 标记可导入的业务子包
│           ├── base.py             # 封装 HTTP 请求和数据库连接
│           ├── crawler.py          # 查询禁飞区、批量采集、按编号去重并入库
│           └── geo.py              # 划分网格、计算查询范围和构造禁飞区几何
├── tests/                          # 存放自动化测试
│   └── test_datadajiang_cli.py     # 验证帮助输出和行政区参数
├── data/                           # 存放静态样例数据，按需使用
└── logs/                           # 保存大疆采集进度和异常日志
```

| 文件 | 用途 |
|---|---|
| [main.py](src/datadajiang/main.py) | 解析参数并启动采集 |
| [config.py](src/datadajiang/config.py) | 加载配置 |
| [core/crawler.py](src/datadajiang/core/crawler.py) | 查询、去重与入库 |
| [core/base.py](src/datadajiang/core/base.py) | HTTP 请求和数据库连接 |
| [core/geo.py](src/datadajiang/core/geo.py) | 网格划分和禁飞区几何构造 |
| [requirements.txt](requirements.txt) | 运行依赖安装清单，可用 `python -m pip install -r requirements.txt` 单独安装 |
| [pyproject.toml](pyproject.toml) | 项目定义、打包规范和启动入口 |

## 5. .env 配置项说明

在项目根目录的 `.env` 中填写下表变量，每行使用 `变量名=值` 格式。Git 忽略该文件。

程序对每个字段按「大疆环境变量 → `.env` → 代码默认值」的顺序取值。采集接口、默认无人机型号、预设区域及入库表名在 Python 配置中维护。[config.py](src/datadajiang/config.py)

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

行政区网格的边长单位为千米，单点查询的半径单位为米。

1. `main.py` 解析命令行参数并使用大疆专用配置。默认启用入库，因此采集前会检查数据库连接。[启动和参数](src/datadajiang/main.py)
2. 参数决定本次使用哪种采集模式。[采集逻辑](src/datadajiang/core/crawler.py)
   - **行政区采集**用 `jc_sheng`、`jc_shi` 查省、市范围。库中没有匹配记录时使用代码中已有的区域预设。程序划分网格，逐格请求大疆接口，再按飞行限制区编号 `area_id` 去重。
   - **单点查询**把中心坐标和半径换算成经纬度矩形，请求大疆接口后在终端显示获取的限制区数量。

### 成果

行政区批量采集到非空结果后，程序重建目标表并写入名称、类型、级别、行政区信息和空间范围（`geom`）。默认表名为 `wrj_jfq_dj`，目标库需启用 PostGIS。

终端显示批量采集的成功与失败网格数、去重前后条数和入库数量。运行日志位于本项目的 `logs/crawler_YYYYMMDD.log`。

### 调用示例

```powershell
# 查看参数
datadajiang --help

# 按行政区分网格采集
datadajiang --region "河南省" --grid-size 200

# 按中心坐标和半径查询
datadajiang --lat 34.72 --lng 113.62 --radius 5000
```

## 7. 测试命令

在项目根目录安装测试依赖并运行 pytest。

```powershell
# 以可编辑模式安装项目，并安装 test 依赖组中的 pytest
python -m pip install -e ".[test]"

# 使用当前 Python 环境运行 tests/ 目录中的测试
python -m pytest
```
