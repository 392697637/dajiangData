# PGSQL 内容介绍

`PGSQL/` 管理 PostgreSQL/PostGIS 的初始化、GIS 业务函数、接口示例、数据迁移与项目数据。查找具体函数、重载和 SQL 定义位置可打开 [函数目录.md]。

## PGSQL 根目录

| 文件 | 用途 |
| --- | --- |
| [函数目录.md] | 按业务和函数名查找 SQL 定义、调用关系与源码位置。 |
| [账号密码.txt] | 数据库连接与账号记录。 |

## `部署/`

| 文件 | 用途 |
| --- | --- |
| [postgresql-init.sql] | 初始化扩展、业务表、数据和函数。含删表语句，执行前核对目标库。 |

## `函数/`

保存通用 GIS 函数和项目业务实现。

### `1base/` · 基础工具与表结构

| 文件 | 用途 |
| --- | --- |
| [0日常.sql] | 汇总业务表备份、空间字段修正和元数据刷新操作。 |
| [1.表信息.sql] | 记录网格、围栏、建筑、地形和航线等表的结构及模板。 |
| [gis_error_log.sql] | 创建相关序列，并重建 GIS 错误日志表。 |
| [gis_drop_function.sql] | 按名称删除数据库函数及其同名重载。 |
| [gis_geojson_to_geom.sql] | 将 GeoJSON 转为 geometry，并补齐多边形环的闭合点。 |
| [gis_refresh_all_tables.sql] | 对用户表执行 ANALYZE，刷新查询规划所用的统计信息。 |
| [README.md] | 说明基础函数的加载顺序、依赖和复用规则。 |

### `2电子围栏/` · 电子围栏、网格和航线规划

| 文件 | 用途 |
| --- | --- |
| [2.1电子围栏创建-函数.sql] | 创建项目围栏表并提供项目围栏查询。 |
| [2.2电子围栏校验-函数..sql] | 检查围栏冲突以及点、航线与原始围栏或缓冲区的关系。 |
| [3.1粗三维网格生成.sql] | 根据项目范围、高度区间和分辨率生成三维网格节点。 |
| [3.2电子围栏打标记.sql] | 将围栏占用范围标记到网格，支持增删改后的局部刷新。 |
| [3.3电子围栏线路自动规划.sql] | 在可飞网格内进行三维 A* 寻路，提供单段和多航点规划入口。 |

### `4建筑/` · 建筑与精细避障

| 文件 | 用途 |
| --- | --- |
| [4.1建筑自动生成.sql] | 由二维建筑面和高度生成三维建筑体，并提供 3D Tiles 生成入口。 |
| [4.2建筑标记.sql] | 在三维网格中标记被建筑占用的节点。 |
| [4.3建筑线路规划精细.sql] | 沿粗规划航线生成精细网格，标记建筑和围栏后再次寻路。 |

### `5poi/` · POI 查询

| 文件 | 用途 |
| --- | --- |
| [5.1POI查询.sql] | 按项目、名称或指定区域查询高德和天地图的 POI。 |

### `6DEM/` · DEM 导入、高程与地形分析

| 文件 | 用途 |
| --- | --- |
| [6.1SQL.TXT] | 记录 PostGIS Raster 扩展、栅格导入和处理命令。 |
| [6.1DEM.sql] | 检查 DEM 表，为几何坐标补高程，并提供批量写入和重置 Z 的函数。 |
| [6.2DEM分析函数.sql] | 计算高程统计、剖面、坡度和净空，并提供等高线生成函数。 |
| [6.3 dem等高线.sql] | 从河南 DEM 栅格重建 100、50、10 米等高距的等高线表。 |
| [import_today_dem.bat] | 在 Windows 上查找 GeoTIFF 并导入 PostGIS 的 gis_dem_henan 表。 |
| [6.DEM.md] | 介绍 GeoTIFF 导入、栅格配置、高程查询与地形分析。 |

### `业务/` · 业务入口

| 文件 | 用途 |
| --- | --- |
| [灵犀一键起飞.sql] | 检查计划航线之间以及计划航线与在飞航线之间的三维冲突。 |

### `校验/` · 通用校验

| 文件 | 用途 |
| --- | --- |
| [9.1校验.sql] | 判断点是否位于指定面内并满足高度范围。 |
| [无人机航线生成.sql] | 构造含起飞、规划、返航与降落的三维航线，并提供日志写入函数。 |

### `聊城/` · 聊城空域和飞行审核

| 文件 | 用途 |
| --- | --- |
| [1.飞行审核.sql] | 校验航线与禁飞区、管控区、计划区域及高度偏差的关系。 |
| [2.空域区块.sql] | 创建空域区块、几何更新触发器和用空计划管理函数。 |
| [3.空域区块校验.sql] | 校验任务的空域、时段、限高、实时偏航和航线冲突。 |
| [4.聊城行政区划数据.sql] | 保存聊城市行政边界并提供空域几何更新语句。 |
| [builddem.sql] | 从 DEM 为建筑补地面高程，计算面积并清理异常记录。 |
| [空域接口-废弃.sql] | 留存旧版空域区块与用空计划查询接口示例。 |

### 函数目录下的运维脚本

| 文件 | 用途 |
| --- | --- |
| [9.2其他.sql] | 汇总网格、数据库连接、表日志模式和空间字段的维护操作。 |
| [9.3清空表日志.sql] | 按保留天数清理航线、错误日志及设备告警历史数据。 |

## `对接/`

保存接口联调 SQL。

| 文件 | 用途 |
| --- | --- |
| [1.已对接接口.sql] | 示例覆盖项目围栏、网格、围栏校验和航线规划。 |
| [2.在对接接口.sql] | 示例覆盖 DEM 配置校验、几何及文本补高程和批量更新。 |
| [3.待对接接口.sql] | 示例覆盖围栏缓冲生成、航点检查和航线检查。 |

## `数据迁移/`

| 文件 | 用途 |
| --- | --- |
| [1.建库.sql] | 创建业务数据库并配置相关扩展和基础依赖。 |
| [2建表.sql] | 重建电子围栏、地面建筑等迁移目标表。 |
| [数据迁移20260608.sql] | 统一公共字段与空间列，并更新、清理迁移数据。 |
| [11校验空间数据.sql] | 检查空间字段、GeoJSON 和几何有效性，记录校验错误。 |
| [gis_project_data.sql] | 逐项目生成网格、初始化围栏并打标，支持分片处理。 |

## `说明/`

| 文件 | 用途 |
| --- | --- |
| [飞行模式说明.md] | 介绍海拔、相对起飞点高度、离地高度和气压高度。 |
| [点线面说明.sql] | 提供点、线、面及其多几何类型的三维 GeoJSON 样例。 |

## `其他/`

| 文件 | 用途 |
| --- | --- |
| [禁飞区.sql] | 创建禁飞区表并写入圆形禁飞区样例。 |
| [7.反制设备.sql] | 保存反制设备规则并校验实时点位是否命中设备范围。 |
| [7.反制设备.md] | 记录反制设备的数据表、接口设计与使用示例。 |

## `bo_project/`

保存项目表的不同来源、迁移版本和空间样例。

| 文件 | 用途 |
| --- | --- |
| [1.1_bo_project.sql] | MySQL 的 bo_project 表结构和项目数据。 |
| [1.1_bo_project-ga.sql] | ga 版本的 MySQL 项目表导出。 |
| [1.1_bo_project_test.sql] | 测试来源的 MySQL 项目表导出。 |
| [1.1_bo_project_test-pg.sql] | 测试项目表的 PostgreSQL 转换版本。 |
| [1.2_bo_project_pg.sql] | 含空间字段的 PostgreSQL/PostGIS 项目表和导入数据。 |
| [1.2_bo_project-ga.sql] | ga 版本的 PostgreSQL/PostGIS 项目表。 |
| [1.c.sql] | ktd_sl 来源的 MySQL 项目表导出。 |
| [1.c-pg.sql] | 1.c.sql 对应的 PostgreSQL 转换版本。 |
| [youtian.sql] | 油田项目的 MySQL 表结构和数据导出。 |
| [youtian-p.sql] | 油田项目表的 PostgreSQL 转换版本。 |
| [youtian-p-y.sql] | 油田项目表的 INSERT 数据脚本。 |
| [kml.kml] | 聊热线路的 KML 空间数据样例。 |
| [shp.sql] | 以 .sql 为扩展名保存的聊热线路 GeoJSON 样例。 |

## 总结

- **准备数据库时**，新库从 `部署/` 入手，历史库按需使用 `数据迁移/` 的脚本。需要导入项目表时，到 `bo_project/` 选取与数据来源及数据库类型匹配的版本。迁移完成后先检查空间字段，再按需初始化项目网格和围栏。空间校验入口见 [11校验空间数据.sql]。
- **处理空间业务时**，围栏规划先准备项目围栏，再生成网格并标记障碍，最后在可飞节点之间寻路。建筑精细规划沿粗规划航线细化网格。DEM 入库后可用于补高程、剖面分析和等高线生成。POI 查询、聊城空域校验、起飞冲突检查和反制设备校验各有独立入口。函数定义见 [函数目录.md]。
- **联调接口时**，从 `对接/` 找调用示例，再核对实际函数签名和返回值。涉及飞行高度时先统一高度基准，涉及几何入参时查看点、线、面样例。参见 [飞行模式说明.md] 和 [点线面说明.sql]。

<!-- 文件链接地址 -->

[函数目录.md]: PGSQL/函数目录.md
[账号密码.txt]: PGSQL/账号密码.txt
[postgresql-init.sql]: PGSQL/部署/postgresql-init.sql
[0日常.sql]: PGSQL/函数/1base/0日常.sql
[1.表信息.sql]: PGSQL/函数/1base/1.表信息.sql
[gis_error_log.sql]: PGSQL/函数/1base/1baseTable/gis_error_log.sql
[gis_drop_function.sql]: PGSQL/函数/1base/1baseFunction/gis_drop_function.sql
[gis_geojson_to_geom.sql]: PGSQL/函数/1base/1baseFunction/gis_geojson_to_geom.sql
[gis_refresh_all_tables.sql]: PGSQL/函数/1base/1baseFunction/gis_refresh_all_tables.sql
[README.md]: PGSQL/函数/1base/1baseFunction/README.md
[2.1电子围栏创建-函数.sql]: PGSQL/函数/2电子围栏/2.1电子围栏创建-函数.sql
[2.2电子围栏校验-函数..sql]: PGSQL/函数/2电子围栏/2.2电子围栏校验-函数..sql
[3.1粗三维网格生成.sql]: PGSQL/函数/2电子围栏/3.1粗三维网格生成.sql
[3.2电子围栏打标记.sql]: PGSQL/函数/2电子围栏/3.2电子围栏打标记.sql
[3.3电子围栏线路自动规划.sql]: PGSQL/函数/2电子围栏/3.3电子围栏线路自动规划.sql
[4.1建筑自动生成.sql]: PGSQL/函数/4建筑/4.1建筑自动生成.sql
[4.2建筑标记.sql]: PGSQL/函数/4建筑/4.2建筑标记.sql
[4.3建筑线路规划精细.sql]: PGSQL/函数/4建筑/4.3建筑线路规划精细.sql
[5.1POI查询.sql]: PGSQL/函数/5poi/5.1POI查询.sql
[6.1SQL.TXT]: PGSQL/函数/6DEM/6.1SQL.TXT
[6.1DEM.sql]: PGSQL/函数/6DEM/6.1DEM.sql
[6.2DEM分析函数.sql]: PGSQL/函数/6DEM/6.2DEM分析函数.sql
[6.3 dem等高线.sql]: <PGSQL/函数/6DEM/6.3 dem等高线.sql>
[import_today_dem.bat]: PGSQL/函数/6DEM/import_today_dem.bat
[6.DEM.md]: PGSQL/函数/6DEM/6.DEM.md
[灵犀一键起飞.sql]: PGSQL/函数/业务/灵犀一键起飞.sql
[9.1校验.sql]: PGSQL/函数/校验/9.1校验.sql
[无人机航线生成.sql]: PGSQL/函数/校验/无人机航线生成.sql
[1.飞行审核.sql]: PGSQL/函数/聊城/1.飞行审核.sql
[2.空域区块.sql]: PGSQL/函数/聊城/2.空域区块.sql
[3.空域区块校验.sql]: PGSQL/函数/聊城/3.空域区块校验.sql
[4.聊城行政区划数据.sql]: PGSQL/函数/聊城/4.聊城行政区划数据.sql
[builddem.sql]: PGSQL/函数/聊城/builddem.sql
[空域接口-废弃.sql]: PGSQL/函数/聊城/空域接口-废弃.sql
[9.2其他.sql]: PGSQL/函数/9.2其他.sql
[9.3清空表日志.sql]: PGSQL/函数/9.3清空表日志.sql
[1.已对接接口.sql]: PGSQL/对接/1.已对接接口.sql
[2.在对接接口.sql]: PGSQL/对接/2.在对接接口.sql
[3.待对接接口.sql]: PGSQL/对接/3.待对接接口.sql
[1.建库.sql]: PGSQL/数据迁移/1.建库.sql
[2建表.sql]: PGSQL/数据迁移/2建表.sql
[数据迁移20260608.sql]: PGSQL/数据迁移/数据迁移20260608.sql
[11校验空间数据.sql]: PGSQL/数据迁移/11校验空间数据.sql
[gis_project_data.sql]: PGSQL/数据迁移/gis_project_data.sql
[飞行模式说明.md]: PGSQL/说明/飞行模式说明.md
[点线面说明.sql]: PGSQL/说明/点线面说明.sql
[禁飞区.sql]: PGSQL/其他/禁飞区.sql
[7.反制设备.sql]: PGSQL/其他/7.反制设备.sql
[7.反制设备.md]: PGSQL/其他/7.反制设备.md
[1.1_bo_project.sql]: PGSQL/bo_project/1.1_bo_project.sql
[1.1_bo_project-ga.sql]: PGSQL/bo_project/1.1_bo_project-ga.sql
[1.1_bo_project_test.sql]: PGSQL/bo_project/1.1_bo_project_test.sql
[1.1_bo_project_test-pg.sql]: PGSQL/bo_project/1.1_bo_project_test-pg.sql
[1.2_bo_project_pg.sql]: PGSQL/bo_project/1.2_bo_project_pg.sql
[1.2_bo_project-ga.sql]: PGSQL/bo_project/1.2_bo_project-ga.sql
[1.c.sql]: PGSQL/bo_project/1.c.sql
[1.c-pg.sql]: PGSQL/bo_project/1.c-pg.sql
[youtian.sql]: PGSQL/bo_project/youtian.sql
[youtian-p.sql]: PGSQL/bo_project/youtian-p.sql
[youtian-p-y.sql]: PGSQL/bo_project/youtian-p-y.sql
[kml.kml]: PGSQL/bo_project/kml.kml
[shp.sql]: PGSQL/bo_project/shp.sql
