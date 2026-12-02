# DATADAJIANG · 大疆

本项目采集大疆地图的无人机禁飞区数据，支持按行政区分网格或按坐标和半径搜索。入口、配置、数据库连接、依赖、日志和输出均位于本目录，可单独运行。

## 安装与运行

```powershell
cd DATA/DATADAJIANG
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py --region "河南省" --grid-size 200
```

在仓库根目录也可执行 `python DATA/DATADAJIANG/main.py --help` 或 `python -m DATA.DATADAJIANG.main --help`。

单点搜索：`python main.py --lat 34.72 --lng 113.62 --radius 5000`，半径单位为米。

网格大小单位：**千米**。

## 独立配置

- `config/settings.py`：本项目接口地址、数据库配置、表名及采集参数。
- `settings.local.json`：本机数据库连接，已从原配置迁入，已加入 Git 忽略规则。
- 新环境可复制 `settings.local.example.json` 为 `settings.local.json` 后填写连接信息。

配置优先级：本项目环境变量 > `settings.local.json` > `config/settings.py` 默认值。

| 环境变量 | 用途 |
|---|---|
| `DAJIANG_DB_HOST` | 数据库主机 |
| `DAJIANG_DB_PORT` | 数据库端口 |
| `DAJIANG_DB_NAME` | 数据库名称 |
| `DAJIANG_DB_USER` | 数据库用户名 |
| `DAJIANG_DB_PASSWORD` | 数据库密码 |

```powershell
$env:DAJIANG_DB_HOST="127.0.0.1"
$env:DAJIANG_DB_PORT="5432"
$env:DAJIANG_DB_NAME="wrj_ky"
$env:DAJIANG_DB_USER="postgres"
$env:DAJIANG_DB_PASSWORD="你的密码"
```

本项目不读取通用 `DB_*` 变量。日志写入本目录 `logs/`；输出路径为本目录 `output/`，与启动时的工作目录无关。

## 数据库

目标库需启用 PostGIS。按区域采集使用本项目连接中的 `jc_sheng` / `jc_shi` 边界表。
默认数据入库表：`wrj_jfq_dj`。

不同项目可在各自配置中指定不同数据库。初次拆分时沿用原连接值，各项目后续分别修改。

## 文件

```text
DATADAJIANG/
├── main.py
├── cli.py
├── config/
│   └── settings.py
├── src/
│   ├── crawler.py
│   ├── base.py
│   └── geo.py

├── settings.local.example.json
├── settings.local.json
└── requirements.txt
```
