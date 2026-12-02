# DATA

**整理日期** 2026-12-02

## 总结

`DATA` 用于采集无人机禁飞区、采集地图兴趣点（POI），以及在 PostgreSQL 数据库之间同步表、函数和视图。大疆、高德、天地图三个采集项目各有独立的入口、依赖、配置和数据库连接，可单独运行。

## 各项目介绍与使用

按各项目说明安装依赖并填写配置后，从仓库根目录运行以下命令。

### DATADAJIANG · 大疆禁飞区

采集大疆地图上的无人机飞行限制区域。可将省、市等行政区划分成网格批量采集，也可用中心坐标和半径查询某个地点周边的禁飞区。默认入库表为 `wrj_jfq_dj`。

以下命令按边长 200 千米的网格采集河南省禁飞区。

```powershell
python DATA/DATADAJIANG/main.py --region "河南省" --grid-size 200
```

[大疆安装、数据库配置和单点查询](DATADAJIANG/README.md)

### DATAGAODE · 高德 POI

采集高德地图上的学校、医院等兴趣点。可按省、市、区县或经纬度矩形查询。按行政区采集时，会按返回的行政区信息筛选结果，并按行政代码分表入库。

以下命令采集聊城市东昌府区的学校，结果写入 `gis_poi_gd_371502_keywords`。

```powershell
python DATA/DATAGAODE/main.py --action poidata --region "东昌府区" --grid-size 50000 --keywords "学校"
```

[高德安装、API Key 配置和查询参数](DATAGAODE/README.md)

### DATATIANDI · 天地图 POI

采集天地图上的公园、学校等兴趣点。可按省、市或经纬度矩形搜索，也可读取分类列表，按类型名称逐个搜索。采集结果去重后默认写入 `gis_poi_td`。

以下命令采集郑州市范围内的公园。

```powershell
python DATA/DATATIANDI/main.py --action poidata --region "郑州市" --grid-size 50000 --keywords "公园"
```

[天地图安装、搜索服务配置和查询参数](DATATIANDI/README.md)

### 数据库同步

在两个 PostgreSQL 数据库之间同步表结构和数据、函数定义及视图定义。可按 Schema 或对象名称指定范围。配置好源库和目标库后，可先查看待同步的表。

```powershell
python -m DATA.数据库同步.maindata --list-tables
```

[数据库同步配置、执行命令和日志](数据库同步/README.md)
