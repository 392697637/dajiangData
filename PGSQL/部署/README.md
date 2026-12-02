# PGSQL 部署说明

**整理日期** 2026-12-02

本目录提供 PostgreSQL/PostGIS 初始化脚本和 `bo_project` 项目数据。初始化脚本用于准备数据库，项目数据则按来源和目标数据库类型选用。

## 数据库初始化

初始化脚本包含扩展安装、业务表与日志表建表、行政区划和禁飞区数据，以及部分 GIS 函数。执行前确认目标数据库已建立，PostGIS、PostGIS Topology、PostGIS SFCGAL 和 TimescaleDB 等脚本引用的扩展已安装，并确认执行账号具备相应权限。[postgresql-init.sql](postgresql-init.sql)

脚本含有 `DROP TABLE` 和 `DROP TABLE ... CASCADE`，会删除并重建部分同名表。初始化可在空库中执行。用于已有数据的库时，应先核对删表范围并备份受影响的数据。

## 项目数据

| 文件类型 | 用途 |
| --- | --- |
| MySQL 导出 | 保留 `bo_project` 表的原始结构与数据，供核对来源或迁移。 |
| PostgreSQL 转换脚本 | 提供普通项目、测试项目和油田项目等版本，可按目标环境选用。 |
| INSERT 数据脚本 | 在目标 `bo_project` 表已经存在且字段匹配时，用于导入对应项目数据。 |
| KML 和 GeoJSON 样例 | 用于检查地图展示或空间转换。`shp.sql` 保存的是 GeoJSON 样例。 |

项目数据文件及来源见 [bo_project 目录](bo_project/)。迁移后可使用空间校验脚本检查几何类型和数据有效性。[空间数据校验脚本](../数据迁移/11校验空间数据.sql)

查询独立 SQL、函数定义和联调入口见 [PGSQL 函数目录](../函数目录.md)。
