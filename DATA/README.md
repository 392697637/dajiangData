# DATA

**整理日期** 2026-12-02

## 总结

`DATA` 用于采集无人机禁飞区、采集地图兴趣点（POI），以及在 PostgreSQL 数据库之间同步表、函数和视图。大疆、高德、天地图三个采集项目各有独立的入口、依赖、配置和数据库连接，可单独运行。

## 各项目介绍与使用

| 项目说明 | 主要功能 |
|---|---|
| [DATADAJIANG](DATADAJIANG/README.md) | 采集大疆地图的无人机飞行限制数据 |
| [DATAGAODE](DATAGAODE/README.md) | 采集高德地图 POI，支持按区县查询和分表入库 |
| [DATATIANDI](DATATIANDI/README.md) | 采集天地图 POI，支持按类型名称批量搜索 |
| [数据库同步](数据库同步/md_DataSync.md) | 按需同步表数据、函数和视图 |
