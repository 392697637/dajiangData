# DATADAJIANG · 大疆

本项目独立采集大疆地图上的无人机飞行限制区域，支持按行政区分网格批量采集，以及按中心坐标和半径查询周边区域。

## 数据库配置

在项目根目录的 `.env` 中填写下表变量，每行使用 `变量名=值` 格式。Git 忽略该文件。

程序对每个字段按「大疆环境变量 → `.env` → 代码默认值」的顺序取值。采集接口、默认无人机型号、预设区域及入库表名在 Python 配置中维护。[config.py](src/datadajiang/config.py)

| 环境变量 | 用途 |
|---|---|
| `DAJIANG_DB_HOST` | 数据库主机 |
| `DAJIANG_DB_PORT` | 数据库端口 |
| `DAJIANG_DB_NAME` | 数据库名称 |
| `DAJIANG_DB_USER` | 用户名 |
| `DAJIANG_DB_PASSWORD` | 密码 |

## 安装与运行

```powershell
cd DATA/DATADAJIANG
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
datadajiang --region "河南省" --grid-size 200
```

安装后可用 `datadajiang --help` 查看参数。

单点可用 `datadajiang --lat 34.72 --lng 113.62 --radius 5000` 查询，半径单位为米。行政区网格的边长单位为千米。

## 运行流程

1. `main.py` 解析命令行参数并使用大疆专用配置。默认启用入库，因此采集前会检查数据库连接。[启动和参数](src/datadajiang/main.py)
2. 参数决定本次使用哪种采集模式。[采集逻辑](src/datadajiang/core/crawler.py)
   - **行政区采集**用 `jc_sheng`、`jc_shi` 查省、市范围。库中没有匹配记录时使用代码中已有的区域预设。程序划分网格，逐格请求大疆接口，再按飞行限制区编号 `area_id` 去重。
   - **单点查询**把中心坐标和半径换算成经纬度矩形，请求大疆接口后在终端显示获取的限制区数量。

## 成果

行政区批量采集到非空结果后，程序重建目标表并写入名称、类型、级别、行政区信息和空间范围（`geom`）。默认表名为 `wrj_jfq_dj`，目标库需启用 PostGIS。

终端显示批量采集的成功与失败网格数、去重前后条数和入库数量。运行日志位于本项目的 `logs/crawler_YYYYMMDD.log`。

## 文件

| 文件 | 用途 |
|---|---|
| [main.py](src/datadajiang/main.py) | 解析参数并启动采集 |
| [config.py](src/datadajiang/config.py) | 加载配置 |
| [core/crawler.py](src/datadajiang/core/crawler.py) | 查询、去重与入库 |
| [requirements.txt](requirements.txt) | 运行依赖安装清单，可用 `python -m pip install -r requirements.txt` 单独安装 |
| [pyproject.toml](pyproject.toml) | 项目定义、打包规范和启动入口 |

## 测试

在项目目录执行 `python -m pip install -e ".[test]"` 安装测试依赖，再运行 `python -m pytest`。
