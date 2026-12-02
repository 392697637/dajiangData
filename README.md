# dajiangData

数据采集拆分为三个独立项目，各自包含入口、配置、数据库连接、依赖和完整实现，可以单独复制运行。

| 项目 | 功能 | 入口 | 配置 | 依赖 |
|---|---|---|---|---|
| [DATADAJIANG](DATA/DATADAJIANG/README.md) | 大疆禁飞区 | `DATA/DATADAJIANG/main.py` | `DATA/DATADAJIANG/config/settings.py` | `DATA/DATADAJIANG/requirements.txt` |
| [DATAGAODE](DATA/DATAGAODE/README.md) | 高德 POI | `DATA/DATAGAODE/main.py` | `DATA/DATAGAODE/config/settings.py` | `DATA/DATAGAODE/requirements.txt` |
| [DATATIANDI](DATA/DATATIANDI/README.md) | 天地图 POI | `DATA/DATATIANDI/main.py` | `DATA/DATATIANDI/config/settings.py` | `DATA/DATATIANDI/requirements.txt` |

## 安装

进入需要运行的项目安装依赖，例如高德：

```powershell
cd DATA/DATAGAODE
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py --help
```

三个目录可分别创建虚拟环境。根目录 `requirements.txt` 汇总三个项目依赖，供旧入口和数据库同步工具使用。

## 运行命令

以下命令在仓库根目录执行，独立入口不再需要 `--category` / `--provider`。

```powershell
# 大疆禁飞区：河南省，网格单位千米
python DATA/DATADAJIANG/main.py --region "河南省" --grid-size 200

# 高德 POI：郑州市学校，网格单位米
python DATA/DATAGAODE/main.py --action poidata --region "郑州市" --grid-size 50000 --keywords "学校"

# 高德 POI：聊城市东昌府区学校，需 jc_xian 中有该区边界
python DATA/DATAGAODE/main.py --action poidata --region "东昌府区" --grid-size 50000 --keywords "学校"

# 高德 POI：东昌府区全部类型
python DATA/DATAGAODE/main.py --action poidata --region "东昌府区" --grid-size 50000 --keywords "all"

# 天地图 POI：郑州市公园，网格单位米
python DATA/DATATIANDI/main.py --action poidata --region "郑州市" --grid-size 50000 --keywords "公园"

# 高德 / 天地图类型列表入库
python DATA/DATAGAODE/main.py --action poitype --save-poi-to-db
python DATA/DATATIANDI/main.py --action poitype --save-poi-to-db
```

## 各自配置数据库

现有数据库连接及 API Key 已分别迁入各项目的 `settings.local.json`，该文件已加入 Git 忽略规则。每个项目可独立修改连接，初始连接值沿用拆分前的配置。

新部署可复制项目内 `settings.local.example.json` 为 `settings.local.json` 后填写。接口地址、入库表名、区域配置及采集参数在各自 `config/settings.py` 中调整。

| 项目 | 数据库环境变量前缀 | API Key 环境变量 |
|---|---|---|
| 大疆 | `DAJIANG_DB_` | 无需 Key |
| 高德 | `GAODE_DB_` | `GAODE_API_KEY` |
| 天地图 | `TIANDI_DB_` | `TIANDI_API_KEY` |

数据库变量后缀为 `HOST`、`PORT`、`NAME`、`USER`、`PASSWORD`。各项目只读取自己的前缀；配置优先级为项目环境变量 > 本项目 `settings.local.json` > 本项目默认值。

```powershell
$env:GAODE_DB_HOST="127.0.0.1"
$env:GAODE_DB_PORT="5432"
$env:GAODE_DB_NAME="wrj_ky"
$env:GAODE_DB_USER="postgres"
$env:GAODE_DB_PASSWORD="你的密码"
$env:GAODE_API_KEY="你的高德Key"
```

目标库需启用 PostGIS。省、市边界查询使用各自连接中的 `jc_sheng` / `jc_shi`；高德区县查询使用 `jc_xian`。日志和输出目录固定在各自项目的 `logs/`、`output/` 下。

## 旧入口兼容

根目录 `main.py` 按指定数据源转发到对应的独立项目，例如原命令仍可执行：

```powershell
python main.py --category poi --provider amap --action poidata --region "东昌府区" --grid-size 50000 --keywords "学校"
```

数据代码和测试统一整理在 [DATA](DATA/README.md) 中：

```text
DATA/
├── DATADAJIANG/    # 大疆独立项目
├── DATAGAODE/      # 高德独立项目
├── DATATIANDI/     # 天地图独立项目
├── src/dbsync.py   # 数据库同步实现
└── tests/          # 采集及项目隔离测试
```

各项目只使用自己的配置与采集实现。测试命令：

```powershell
python -B -m unittest discover -s DATA/tests -v
```

## 其他工具与文档

- [POI 详细说明](PGSQL/说明/md_Poi.md)
- [大疆详细说明](md_DaJiang.md)
- [PostgreSQL/PostGIS 脚本说明](PGSQL/说明/md_PgSql.md)
- 数据库同步使用根目录 `maindata.py`、`datasettings.py` 和 `DATA/src/dbsync.py`。
