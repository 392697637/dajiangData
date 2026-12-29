# bo_project 项目数据说明

**整理日期** 2026-12-29

本目录保存 `bo_project` 表的 MySQL 原始导出、PostgreSQL/PostGIS 转换脚本、单独的数据导入脚本和空间数据样例。按项目来源和目标库选择对应版本。

## 文件清单

| 文件 | 类型 | 用途 |
| --- | --- | --- |
| [1.1_bo_project.sql](1.1_bo_project.sql) | MySQL 导出 | `bo_project` 表结构和项目数据，也是主 PostgreSQL 版本的转换来源。 |
| [1.1_bo_project-ga.sql](1.1_bo_project-ga.sql) | MySQL 导出 | ga 版本的项目表结构和数据。 |
| [1.1_bo_project_test.sql](1.1_bo_project_test.sql) | MySQL 导出 | 测试项目的表结构和数据。 |
| [1.2_bo_project_pg.sql](1.2_bo_project_pg.sql) | PostgreSQL/PostGIS 脚本 | 由 MySQL 主版本转换，包含项目表结构、空间字段和数据。 |
| [1.2_bo_project-ga.sql](1.2_bo_project-ga.sql) | PostgreSQL/PostGIS 脚本 | ga 版本的项目表和数据。 |
| [1.1_bo_project_test-pg.sql](1.1_bo_project_test-pg.sql) | PostgreSQL 脚本 | 测试项目数据的转换版本。 |
| [1.c.sql](1.c.sql) | MySQL 导出 | `ktd_sl` 来源的项目表和数据。 |
| [1.c-pg.sql](1.c-pg.sql) | PostgreSQL 脚本 | `1.c.sql` 对应的转换版本。 |
| [youtian.sql](youtian.sql) | MySQL 导出 | 油田项目的表结构和数据。 |
| [youtian-p.sql](youtian-p.sql) | PostgreSQL 脚本 | 油田项目数据的转换版本。 |
| [youtian-p-y.sql](youtian-p-y.sql) | INSERT 数据脚本 | 目标表已存在且字段匹配时，导入油田项目数据。 |
| [kml.kml](kml.kml) | KML 样例 | 聊热线路的空间数据，可用于地图展示和格式转换检查。 |
| [shp.sql](shp.sql) | GeoJSON 样例 | 以 `.sql` 命名的聊热线路 GeoJSON Feature，可用作空间数据样例。 |

新库的业务扩展和基础对象由部署目录初始化。项目数据另按目标库选择上表对应脚本。[数据库初始化](../README.md#数据库初始化)

## 转换与导入

主版本以 PostgreSQL 17 和 PostGIS 3.6 为转换目标。转换时保留 `bo_project` 的表结构和完整项目数据。[MySQL 源文件](1.1_bo_project.sql) · [PostgreSQL 转换结果](1.2_bo_project_pg.sql)

全量建表版本含 `DROP TABLE`，执行前确认目标表的数据可覆盖。导入主 PostgreSQL 版本后，可对项目范围 `region_shape` 和服务区域 `service_coordinate` 使用 `ST_IsValid` 检查几何有效性。
