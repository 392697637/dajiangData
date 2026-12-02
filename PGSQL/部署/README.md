# PGSQL 部署说明

**整理日期** 2026-12-02

本目录提供 PostgreSQL/PostGIS 初始化脚本和 `bo_project` 项目数据。初始化脚本用于准备数据库，项目数据则按来源和目标数据库类型选用。

## 数据库初始化

初始化脚本包含扩展安装、业务表与日志表建表、行政区划和禁飞区数据，以及部分 GIS 函数。执行前确认目标数据库已建立，PostGIS、PostGIS Topology、PostGIS SFCGAL 和 TimescaleDB 等脚本引用的扩展已安装，并确认执行账号具备相应权限。[postgresql-init.sql](postgresql-init.sql)

脚本含有 `DROP TABLE` 和 `DROP TABLE ... CASCADE`，会删除并重建部分同名表。初始化可在空库中执行。用于已有数据的库时，应先核对删表范围并备份受影响的数据。

## 项目数据

项目数据的文件清单、转换来源和导入说明位于 `bo_project/`。[bo_project 项目数据说明](bo_project/README.md)

查询独立 SQL、函数定义和联调入口见 [PGSQL 函数目录](../函数目录.md)。
