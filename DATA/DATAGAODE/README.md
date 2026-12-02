# DATAGAODE · 高德

本目录包含完整代码，可单独复制运行。入口、配置、数据库连接、依赖、日志和输出均位于本目录。

## 安装与运行

```powershell
cd DATA/DATAGAODE
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py --action poidata --region "东昌府区" --grid-size 50000 --keywords "学校"
```

在仓库根目录也可执行 `python DATA/DATAGAODE/main.py --help` 或 `python -m DATA.DATAGAODE.main --help`。

类型列表：`python main.py --action poitype`；附加 `--save-poi-to-db` 将类型列表入库。

矩形搜索：`python main.py --action poidata --lat-min 34.65 --lat-max 34.80 --lng-min 113.55 --lng-max 113.75 --keywords "学校"`。

全部类型：将 `--keywords` 改为 `"all"`；高德查询全部类型。

网格大小单位：**米**。

## 独立配置

- `config/settings.py`：本项目接口地址、数据库配置、表名及采集参数。
- `settings.local.json`：本机数据库连接和 API Key，已从原配置迁入，已加入 Git 忽略规则。
- 新环境可复制 `settings.local.example.json` 为 `settings.local.json` 后填写连接信息。

配置优先级：本项目环境变量 > `settings.local.json` > `config/settings.py` 默认值。

| 环境变量 | 用途 |
|---|---|
| `GAODE_DB_HOST` | 数据库主机 |
| `GAODE_DB_PORT` | 数据库端口 |
| `GAODE_DB_NAME` | 数据库名称 |
| `GAODE_DB_USER` | 数据库用户名 |
| `GAODE_DB_PASSWORD` | 数据库密码 |
| `GAODE_API_KEY` | 本项目 API Key |

```powershell
$env:GAODE_DB_HOST="127.0.0.1"
$env:GAODE_DB_PORT="5432"
$env:GAODE_DB_NAME="wrj_ky"
$env:GAODE_DB_USER="postgres"
$env:GAODE_DB_PASSWORD="你的密码"
```

本项目不读取通用 `DB_*` 变量。日志写入本目录 `logs/`；输出路径为本目录 `output/`，与启动时的工作目录无关。

## 数据库

目标库需启用 PostGIS。按区域采集使用本项目连接中的 `jc_sheng` / `jc_shi` 边界表。
高德还支持 `jc_xian` 区县表；东昌府区需有 `xianname="东昌府区"` 的边界记录。

高德按行政代码入库，如学校数据表 `gis_poi_gd_371502_keywords`，全类型表 `gis_poi_gd_371502`。

不同项目可在各自配置中指定不同数据库。初次拆分时沿用原连接值，各项目后续分别修改。

## 文件

```text
DATAGAODE/
├── main.py
├── cli.py
├── config/
│   └── settings.py
├── src/
│   ├── crawler.py
│   ├── base.py
│   └── geo.py
├── poi_types.py
├── settings.local.example.json
├── settings.local.json
└── requirements.txt
```
