# DATAGEO · 公开地理数据采集

**整理日期** 2026-12-02

## 1. 项目简介

DATAGEO 从 OpenStreetMap 采集行政区划、建筑、道路、铁路、水系和土地利用数据。可以按国家或地区下载 OSM PBF，也可以转换已有的 OSM XML、地区 PBF 或全球 Planet 文件。[Geofabrik 数据下载说明](https://www.geofabrik.de/en/data/download.html) · [OpenStreetMap Planet](https://planet.openstreetmap.org/pbf/)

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
├── src/datageo/                    # 地理数据采集源码包
│   ├── __init__.py                 # Python 包入口
│   ├── main.py                     # 区域列表、在线采集和离线转换命令
│   ├── config.py                   # 加载项目 .env 和系统环境变量
│   └── core/
│       ├── __init__.py             # 采集与转换子包
│       ├── source.py               # 下载区域目录和 PBF 缓存
│       ├── levels.py               # 识别区划级别与国家映射
│       ├── layers.py               # 定义图层和 OSM 标签规则
│       ├── extract.py              # 解析 OSM 对象和点线面几何
│       └── export.py               # 流式写入 GeoJSON 及运行清单
├── data/                           # 本地样例和下载数据
│   ├── sample.osm                  # 包含行政区划和常用地理图层的合成样例
│   └── cache/                      # 在线采集时创建的 PBF 缓存
├── output/                         # 自动创建的分层 GeoJSON 成果目录
└── tests/                          # 自动化测试
    └── test_workflow.py            # 图层转换、行政级别和下载缓存测试
```

每次转换生成 `output/<地区>/<批次>/`，下面的 `point/`、`line/`、`polygon/` 存放对应几何的 GeoJSON。行政区划文件按级别命名，如 `polygon/county.geojson`。其他文件按图层命名，如 `polygon/building.geojson`、`line/road.geojson`。`manifest.json` 记录所选图层、输出文件及要素条数。批次目录在处理成功后发布。

## 5. .env 配置项说明

在项目目录复制 `.env.example` 为 `.env` 后即可调整路径和下载配置。系统环境变量优先于 `.env`。

| 配置项 | 用途 |
|---|---|
| `DATAGEO_CACHE_DIR` | PBF 缓存目录，默认 `data/cache` |
| `DATAGEO_OUTPUT_DIR` | GeoJSON 输出目录，默认 `output` |
| `DATAGEO_INDEX_URL` | Geofabrik 区域目录地址 |
| `DATAGEO_PLANET_URL` | 全球 Planet PBF 地址 |
| `DATAGEO_TIMEOUT` | 连接和读取超时配置 |

## 6. 运行示例

省略 `--layer` 时采集行政区划。可重复传入 `--layer` 选择多个图层，或用 `--layer all` 处理全部图层。`--geometry` 筛选点、线、面，`--level` 筛选行政区划级别。

```powershell
# 查看地区 ID
datageo regions --parent asia

# 下载中国提取包，输出各级行政区划的点、线和面
datageo fetch --region china --country-code CN

# 采集同一地区的行政区划和建筑
datageo fetch --region liechtenstein --layer admin --layer building

# 只输出县级和村级的点、面图层
datageo fetch --region china --country-code CN --geometry polygon --geometry point --level county --level village

# 使用自带的合成样例离线导出全部图层
datageo convert --input data/sample.osm --region sample --country-code CN --layer all

# 转换已有的全球 Planet 文件，输出国家级几何
datageo convert --input D:/osm/planet-latest.osm.pbf --region world --level country
```

`datageo fetch --region world` 会下载全球 Planet。默认优先复用本地缓存，`--refresh` 会重新下载。单国提取包可通过 `--country-code` 指定级别映射所用的国家提示，优先使用要素自身的 ISO 标签。按 `--level 6` 可直接筛选 OSM 原始级别。

自定义映射文件用国家代码作为外层键，用 OSM 原始数字作为内层键。例如 `{"DE":{"4":"province"}}`。将文件路径传给 `--level-map` 后即可按规则生成对应图层。

## 7. 测试命令

```powershell
# 安装项目以及 pytest 测试依赖
python -m pip install -e ".[test]"

# 运行图层转换、行政级别和下载缓存测试
python -m pytest
```
