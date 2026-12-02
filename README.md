# dajiangData

## 项目概览

本仓库用于低空飞行业务的空间数据采集、入库、分析和地图展示。采集数据包括禁飞区和兴趣点（POI），数据库脚本覆盖电子围栏、空域校验、航线规划和地形分析。

## 一级目录

### DATA · 数据采集与同步

采集大疆禁飞区、高德 POI 和天地图 POI，并提供数据库同步工具。[采集说明](DATA/README.md) · [数据库同步说明](DATA/数据库同步/md_DataSync.md)

### Doc · 技术文档

存放技术方案和业务流程图，包括倾斜摄影障碍物入库方案及一键起飞流程。[浏览技术文档](Doc/)

### Geoserver · 图层样式

存放用于电子围栏、试飞区和等高线等地图图层的 GeoServer SLD 样式。[浏览图层样式](Geoserver/)

### HTML · 地图示例

提供 Cesium 三维地图示例和 3D Tiles 生成说明，用于查看模型和地图瓦片。[三维地图示例](HTML/3d.html) · [3D Tiles 说明](HTML/3dtiles.md)

### PGSQL · 空间数据库脚本

存放 PostgreSQL/PostGIS 建库、迁移和接口联调脚本，以及围栏、三维网格、航线规划、DEM 和 POI 查询函数。[PGSQL 概览](PGSQL/md_PgSql.md) · [函数目录](PGSQL/函数目录.md)
