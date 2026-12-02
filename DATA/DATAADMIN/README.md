# DATAADMIN · 世界行政区划 GeoJSON 采集

**整理日期** 2026-12-02

## 1. 项目简介

按指定国家或地区下载 OpenStreetMap 的 OSM PBF，也可转换本地 OSM XML、PBF 或全球 Planet 文件。成果按几何类型组织为 `point/`、`line/`、`polygon/`，每种类型下面按行政级别输出 GeoJSON。[Geofabrik 数据下载说明](https://www.geofabrik.de/en/data/download.html) · [OpenStreetMap Planet](https://planet.openstreetmap.org/pbf/)

行政面可生成同一 OSM ID 的范围面、边界线和面内代表点。源数据中标注的地名节点和开放行政边界线也会导出，通过 `representation` 区分。乡镇和村级要素的覆盖取决于提取包及当地 OSM 标注情况。缺失边界成员的行政关系会计入运行清单。[Geofabrik 提取范围说明](https://download.geofabrik.de/technical.html)

| 目录级别 | 含义 | 内置中国 OSM 级别 |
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
- 全球 Planet 和节点索引均占用大量磁盘空间。项目对全球和体积较大的提取包自动启用磁盘索引。[OSM Planet 文件列表](https://planet.openstreetmap.org/pbf/) · [Osmium 索引类型](https://docs.osmcode.org/osmium/latest/osmium-index-types.html)

## 3. 安装

```powershell
# 从仓库根目录进入项目
cd DATA/DATAADMIN

# 创建并激活本项目的虚拟环境
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 安装运行依赖并注册 dataadmin 命令
python -m pip install -e .
```

`requirements.txt` 是运行依赖安装清单，`pyproject.toml` 定义包和命令行入口。

## 4. 目录说明与项目架构

```text
DATAADMIN/
├── .env.example                  # 本机配置模板
├── .gitignore                     # 忽略本机配置、下载缓存、输出和虚拟环境
├── README.md                      # 项目说明
├── pyproject.toml                 # 包配置、依赖声明与命令行入口
├── requirements.txt               # 运行依赖安装清单
├── src/dataadmin/
│   ├── __init__.py                 # Python 包入口
│   ├── main.py                     # 区域列表、在线采集和离线转换命令
│   ├── config.py                   # 加载项目 .env 和系统环境变量
│   └── core/
│       ├── __init__.py             # 采集与转换子包
│       ├── source.py               # 下载区域目录和 PBF 缓存
│       ├── levels.py               # 识别区划级别与国家映射
│       ├── extract.py              # 解析 OSM 对象和点线面几何
│       └── export.py               # 流式写入 GeoJSON 及运行清单
├── data/
│   ├── sample.osm                  # 带县界、乡界和村点的合成样例
│   └── cache/                      # 在线采集时创建的 PBF 缓存
├── output/                         # 自动创建的分层 GeoJSON 成果目录
└── tests/
    └── test_workflow.py            # 样例转换、行政级别和下载缓存测试
```

输出路径为 `output/<地区>/<批次>/<几何类型>/<级别>.geojson`。对应同一行政面的点、线、面共享要素 ID。批次目录在处理成功后发布。

## 5. .env 配置项说明

在项目目录复制 `.env.example` 为 `.env` 后即可调整路径和下载配置。系统环境变量优先于 `.env`。

| 配置项 | 用途 |
|---|---|
| `DATAADMIN_CACHE_DIR` | PBF 缓存目录，默认 `data/cache` |
| `DATAADMIN_OUTPUT_DIR` | GeoJSON 输出目录，默认 `output` |
| `DATAADMIN_INDEX_URL` | Geofabrik 区域目录地址 |
| `DATAADMIN_PLANET_URL` | 全球 Planet PBF 地址 |
| `DATAADMIN_TIMEOUT` | 连接和读取超时配置 |

## 6. 运行示例

```powershell
# 查看地区 ID
dataadmin regions --parent asia

# 下载中国提取包，输出全部几何类型与级别
dataadmin fetch --region china --country-code CN

# 依次采集多个小地区
dataadmin fetch --region liechtenstein --region monaco

# 只输出县级和村级的点、面图层
dataadmin fetch --region china --country-code CN --geometry polygon --geometry point --level county --level village

# 使用自带的合成样例进行离线转换
dataadmin convert --input data/sample.osm --region sample --country-code CN

# 转换已有的全球 Planet 文件，输出国家级几何
dataadmin convert --input D:/osm/planet-latest.osm.pbf --region world --level country
```

`dataadmin fetch --region world` 会下载全球 Planet。默认优先复用本地缓存，`--refresh` 会重新下载。单国提取包可通过 `--country-code` 指定级别映射所用的国家提示，优先使用要素自身的 ISO 标签。按 `--level 6` 可直接筛选 OSM 原始级别。

自定义映射文件用国家代码作为外层键，用 OSM 原始数字作为内层键。例如 `{"DE":{"4":"province"}}`。将文件路径传给 `--level-map` 后即可按规则生成对应图层。

## 7. 测试命令

```powershell
# 安装项目以及 pytest 测试依赖
python -m pip install -e ".[test]"

# 运行样例转换、行政级别和下载缓存测试
python -m pytest
```
