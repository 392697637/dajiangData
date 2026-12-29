# DATASHP · GeoJSON 转 Shapefile

**整理日期** 2026-12-29

## 1. 项目简介

DATASHP 把 GeoJSON 批量转换为 Shapefile，按几何形态自动分成点、线、面三个图层。它解决 GeoJSON 交付时的几个常见痛点：中文字段名和属性值、DBF 的 10 字符字段名限制、坐标参考声明、以及按几何类型分开管理。

| 能力 | 说明 |
|---|---|
| 几何分层 | Point/MultiPoint → 点层，LineString/MultiLineString → 线层，Polygon/MultiPolygon → 面层 |
| 中文属性 | 属性编码可设为 UTF-8 或 GBK，自动写 `.cpg` 声明，中文属性值完整保留 |
| 字段规整 | 非 ASCII 或超长字段名规整为 10 字符内并去重，原名写入 `manifest.json` 便于追溯 |
| 类型推断 | 按非空值推断整数、浮点或文本字段，布尔值写为 Y/N |
| 面环定向 | 按 Shapefile 约定纠正多边形外环顺时针、内环逆时针 |
| 坐标声明 | 默认 WGS84，可选 CGCS2000，写出 `.prj`；两者在本尺度下坐标数值一致 |
| 批量转换 | 传入目录时递归查找 `.geojson` / `.json`，逐文件独立成批 |
| 成果清单 | 每次运行写出 `manifest.json`，记录来源、条数、字段映射、编码和许可 |

> 坐标说明：CGCS2000 与 WGS84 在城市规划尺度下米级以内等价，程序只改 `.prj` 声明、不改坐标数值。境外坐标不要设置 CGCS2000。

## 2. 环境要求

- Python 3.10 或更高版本，以及 pip。
- 运行依赖仅 `pyshp` 和 `python-dotenv`，无需 GDAL 即可转换。
- 如需用 QGIS / GDAL 复核成果，可另装 GDAL；项目本身不依赖它。

## 3. 安装

```powershell
cd DATA/24DATASHP
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
```

`requirements.txt` 是运行依赖清单，`pyproject.toml` 定义包和命令行入口 `datashp`。

## 4. 配置

复制 `.env.example` 为 `.env` 后按需修改。系统环境变量优先于 `.env`。

| 变量 | 默认值 | 说明 |
|---|---|---|
| `DATASHP_OUTPUT_DIR` | `data/output` | 成果输出目录，相对路径以项目根目录为基准 |
| `DATASHP_ENCODING` | `utf-8` | 属性编码，`utf-8` 或 `gbk` |
| `DATASHP_CRS` | `wgs84` | 坐标声明，`wgs84` 或 `cgcs2000` |
| `DATASHP_MAX_TEXT_BYTES` | `254` | 单条文本字段的字节上限，1 至 254 |

命令行参数 `--output` / `--encoding` / `--crs` 会覆盖同名配置。

可用仓库自带的 GeoJSON 验证本机安装。[转换样例](data/sample.geojson) · [配置模板](.env.example)

## 5. 使用

```powershell
# 查看当前配置
datashp settings

# 转换单个 GeoJSON
datashp convert --input .\data\sample.geojson

# 转换目录（递归）
datashp convert --input .\data\source --output .\data\output

# 只要建筑和道路对应的几何类别，只要点层示例
datashp convert --input .\data\sample.geojson --layer point --layer line

# 指定 GBK 编码和 CGCS2000 声明
datashp convert --input .\data\sample.geojson --encoding gbk --crs cgcs2000
```

### 参数

| 参数 | 说明 |
|---|---|
| `--input` | 必填，GeoJSON 文件或包含 GeoJSON 的目录 |
| `--output` | 输出目录，默认读取项目配置 |
| `--layer` | 只输出 point / line / polygon，可重复，默认全部 |
| `--crs` | wgs84 或 cgcs2000，默认读取项目配置 |
| `--encoding` | utf-8 或 gbk，默认读取项目配置 |

## 6. 输出结构

```text
data/output/
└── <源文件名>/
    └── <时间戳_随机码>/
        ├── point.shp / .shx / .dbf / .prj / .cpg
        ├── line.shp  / ...
        ├── polygon.shp / ...
        └── manifest.json
```

每次运行新建独立目录，不覆盖历史成果。`manifest.json` 示例：

```json
{
  "source": "C:/.../sample.geojson",
  "created_at": "2026-12-11T02:00:00+00:00",
  "encoding": "utf-8",
  "crs": "wgs84",
  "layers": {
    "point": {
      "file": "point.shp",
      "features": 2,
      "fields": [{"name": "F1", "source": "名称", "type": "C", "size": 10, "decimal": 0}]
    }
  }
}
```

## 7. 字段映射规则

DBF 字段名最长 10 字符且不支持中文。程序按以下顺序规整：

1. 保留 ASCII 字母、数字和下划线并转大写；
2. 非 ASCII 或空名按字段序号回退为 `F1`、`F2` …；
3. 以数字开头时前加 `F`；
4. 重名追加 `2`、`3` … 去重；
5. 原名写入 `manifest.json` 的 `source` 字段。

属性类型：整数 → N(0 位小数)，含浮点 → N(6 位小数)，文本/混合 → C，布尔 → Y/N。文本按字节裁剪，遇到多字节字符边界丢弃残缺字节，不会出现半个汉字。

## 8. 目录说明

代码按「读取 → 加工 → 编排/写出 → 命令」分层，与同项目群的 DATAGEO 保持一致：

```text
24DATASHP/
├── .env.example              # 配置示例
├── .gitignore
├── README.md
├── pyproject.toml            # 包配置和命令行入口
├── requirements.txt          # 运行依赖清单
├── src/datashp/
│   ├── __init__.py
│   ├── main.py               # 命令行入口和日志
│   ├── config.py             # 读取 .env 和系统环境变量
│   ├── cli/
│   │   ├── arguments.py      # 命令参数定义
│   │   └── commands.py       # 命令执行
│   ├── sources/              # 数据读取与校验
│   │   ├── __init__.py
│   │   └── geojson.py        # 读取并校验 GeoJSON，标准化为要素
│   ├── processing/           # 要素加工
│   │   ├── __init__.py
│   │   ├── layers.py         # 几何类别、类型集合、Shapefile 形状类型
│   │   ├── attributes.py     # 字段名规整、类型推断、文本裁剪
│   │   └── geojson_features.py # collect_features 回调：要素按类别交给写出器
│   └── core/                 # 核心编排与写出
│       ├── __init__.py
│       ├── workflow.py       # 编排：collect 回调 + export_run 原子发布
│       ├── shapefile.py      # LayerWriter 写出器 + 环定向 + .prj/.cpg + manifest
│       ├── coordinates.py    # 目标坐标系与 .prj 声明
│       └── logger.py         # 按日期写日志
├── data/output/              # 成果目录（gitignore）
├── logs/                     # 运行日志（gitignore）
└── tests/                    # pytest 测试
```

分层职责：`sources` 只负责读取校验，输出要素列表；`processing` 定义几何/字段规则并把要素分流给写出器；`core.workflow` 用 `collect(writer)` 回调把「收集」和「落盘」解耦，`core.shapefile.LayerWriter` 负责写盘，全部写完后由 `export_run` 原子发布成果目录；`cli` 只做参数解析与命令分发。这样任一层都可单独替换，例如增加数据源只需在 `sources` 加文件，不必动编排和写出。

## 9. 测试

```powershell
python -m pip install -e ".[test]"
python -m pytest -q
```

## 10. 合规

对外使用源自 OpenStreetMap 的数据时保留 `© OpenStreetMap contributors` 署名，并按 ODbL 1.0 开放派生数据。中国行政边界不要使用 OSM 数据作为对外发布的权威边界，公开出版或展示地图须依法取得审图号。
