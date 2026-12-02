# PGSQL / PostGIS 使用说明

`PGSQL/` 包含电子围栏、三维网格、航线规划、空域校验、DEM、POI 查询和数据迁移脚本。完整的文件与函数清单见 [目录与函数索引](PGSQL/目录与函数索引.txt)。

## 按任务查入口

| 任务 | 主要入口 | 文件 |
| --- | --- | --- |
| 基础表、GeoJSON 和维护 | `gis_error_log`、`gis_drop_function`、`gis_geojson_to_geom`、`gis_refresh_all_tables` | [基础模块](PGSQL/函数/1base/) |
| 项目围栏创建和查询 | `gis_electric_fence_project`、`gis_get_electric_fence_project` | [围栏创建](PGSQL/函数/2电子围栏/2.1电子围栏创建-函数.sql) |
| 围栏冲突、点线与缓冲区校验 | `gis_check_electric_fence`、`gis_electric_fence_check_*`、`gis_electric_fence_buffer` | [围栏校验](PGSQL/函数/2电子围栏/2.2电子围栏校验-函数..sql) |
| 三维网格生成和围栏障碍标记 | `gis_generate_3d_grid`、`gis_mark_electric_fence`、`gis_refresh_electric_fence*` | [粗网格](PGSQL/函数/2电子围栏/3.1粗三维网格生成.sql)、[围栏标记](PGSQL/函数/2电子围栏/3.2电子围栏打标记.sql) |
| 单段和多航点规划 | `gis_astar_3d_flight_plan`、`gis_flight_paths_plan` | [三维规划](PGSQL/函数/2电子围栏/3.3电子围栏线路自动规划.sql) |
| 建筑障碍和走廊内精细规划 | `gis_generate_building_3d`、`gis_mark_buildings`、`gis_astar_3d_flight_plan_build` | [建筑模块](PGSQL/函数/4建筑/) |
| POI 查询 | `gis_query_poi`，数据源 `gd` 为高德、`td` 为天地图 | [POI 查询](PGSQL/函数/5poi/5.1POI查询.sql) |
| DEM 检查、补高程和地形分析 | `gis_dem_validate`、`gis_dem_elevation_base`、`gis_dem_profile_by_line`、`gis_dem_generate_contour_table` | [DEM 模块](PGSQL/函数/6DEM/) |
| 聊城飞行审核、计划时段和实时偏航 | `gis_flight_task_airspace`、`gis_flight_airspace_check`、`gis_uav_flight_deviation_check` | [聊城模块](PGSQL/函数/聊城/) |
| 机库起降航线和一键起飞冲突 | `gis_uav_flight_deviation_line`、`gis_uav_flight_takeoff_check` | [航线构造](PGSQL/函数/校验/无人机航线生成.sql)、[一键起飞](PGSQL/函数/业务/灵犀一键起飞.sql) |
| 反制设备规则维护和校验 | `gis_counter_device`、`gis_counter_device_check` | [反制设备](PGSQL/其他/7.反制设备.sql) |
| 迁移后校验和项目数据初始化 | `gis_validate_table`、`gis_project_data`、`gis_project_data_batch` | [数据迁移](PGSQL/数据迁移/) |

## 部署与联调

1. 在目标数据库启用 `postgis`。DEM 导入和栅格分析还需要 `postgis_raster`。使用 SFCGAL、Topology 或 TimescaleDB 的初始化脚本时，先确认对应扩展已安装。可对照 [建库脚本](PGSQL/数据迁移/1.建库.sql) 和 [汇总初始化脚本](PGSQL/部署/postgresql-init.sql)。
2. 根据目标模块准备业务表、日志表和模板表。汇总初始化、表模板和日志表脚本均含删表语句，已有数据库应先核对执行范围。参见 [表结构](PGSQL/函数/1base/1.表信息.sql) 和 [日志表脚本](PGSQL/函数/1base/1baseTable/gis_error_log.sql)。
3. 先加载 `gis_drop_function.sql`，再加载业务所需的 `gis_geojson_to_geom.sql`。需要统一日志或机库起降航线时，在业务脚本前加载 `无人机航线生成.sql`。参见 [基础函数说明](PGSQL/函数/1base/1baseFunction/README.md)。
4. 围栏模块先加载围栏创建与校验，再加载粗网格、围栏打标和规划函数。使用建筑精细规划时，再加载建筑生成、障碍打标与精细规划。DEM 先加载 `6.1DEM.sql`，再加载 `6.2DEM分析函数.sql`。
5. 部署后核对函数参数、动态项目表、`geom` 的 SRID 和 Z 高度基准，以及 `fence_type`、`use_enabled`、`block_mask`、`is_flyable` 等字段。围栏重建、打标或批量补高程的调用会写库。参见 [对接示例](PGSQL/对接/)。

可在目标数据库查询扩展和已加载的函数签名。

```sql
SELECT extname, extversion
FROM pg_extension
WHERE extname IN ('postgis', 'postgis_raster');

SELECT n.nspname AS schema_name,
       p.proname AS function_name,
       pg_get_function_identity_arguments(p.oid) AS arguments
FROM pg_proc AS p
JOIN pg_namespace AS n ON n.oid = p.pronamespace
WHERE n.nspname = 'public'
  AND p.proname IN ('gis_check_electric_fence', 'gis_astar_3d_flight_plan', 'gis_dem_validate')
ORDER BY p.proname, arguments;
```

## 电子围栏与三维规划

`gis_check_electric_fence` 用于新增或编辑校验。几何和参数有效后，类型 `1` 禁飞区无需做类型冲突检查，类型 `2` 管控区检查与禁飞区的冲突，类型 `3` 试飞区检查与禁飞区或管控区的冲突。调用方以返回的 `code`、`msg` 和冲突字段为准。

原始点线校验检查启用的禁飞区和管控区，筛选条件为 `status='1'`、`del_flag=false` 和 `use_enabled=true`。缓冲函数的半径单位为米。`p_return_geojson` 默认 `false`，此时几何列仍返回，GeoJSON 列为 `NULL`。缓冲生成与缓冲航线检测均有公共表版和项目版重载，应核对参数签名。

| 返回项 | 含义 |
| --- | --- |
| `code`、`msg` | 执行状态和详细说明 |
| `ischeck` | 点线校验中表示是否命中围栏。缓冲生成函数中表示是否生成有效缓冲区 |
| `check_type` | 点常见 `p_inner`、`p_outer`，线常见 `ln_within`、`ln_outside`、`ln_crosses`、`ln_enters`、`ln_overlaps`。成功生成缓冲区为 `b_generated` |
| 围栏几何字段 | 命中结果可含原始围栏几何。缓冲结果可含缓冲面与立体几何 |

三维规划读取项目网格 `gis_grid_nodes_{project_id}` 或公共网格 `gis_grid_nodes`，用 `is_flyable` 选择可飞节点。先生成网格和更新障碍标记，再使用单段或多航点入口。核心 `gis_astar_3d_flight` 在缺少可用网格、寻路失败或异常时返回失败码和空航线。长距离规划另有围栏检查通过后的直达分支。联调时同时检查 `code`、`msg` 和实际返回的航线字段。

## 飞行校验与高度基准

`gis_uav_flight_deviation_line` 以输入航点 Z 为相对机库高度，根据机库参数生成起飞、规划、返航和降落航段。`p_is_altitude` 控制输出基准，输出海拔时以机库起飞点海拔统一换算。调用前要统一输入航线的高度基准。参见 [高度概念说明](PGSQL/说明/飞行模式说明.md)。

`gis_uav_flight_takeoff_check` 比较计划航线之间、计划航线与在飞航线之间的三维空间距离。中心线距离小于安全间距时判定冲突，函数返回 `plan_conflicts` 和 `realtime_conflicts`。空域启用和用空时段由聊城空域校验模块处理。

## DEM 导入与等高线

Windows 批处理首先查找 `E:\DEM\HENAN_4326.tif`，再查找按当天日期命名的 TIF，最后查找今天修改的最新 TIF。需预先把 `raster2pgsql` 和 `psql` 加入 PATH，确认数据库连接和目标库的 `postgis_raster` 扩展。参见 [导入脚本](PGSQL/函数/6DEM/import_today_dem.bat)。

脚本按 SRID 4326 和 `256×256` 像素分块，生成 `E:\DEM\gis_dem_henan.sql`，随后导入 `public.gis_dem_henan` 并查询瓦片数。`raster2pgsql -s 4326` 设置入库 SRID，输入栅格需事先具有对应坐标系。脚本会重写同名 SQL 文件，目标表已存在时需另行确定追加或重建方式。

高程函数可按 `jc_sheng.gis_dem_table` 选择省级 DEM 表。导入后检查瓦片行数和实际 SRID，再调用 `gis_dem_validate()` 核验省级配置。按 100、50、10 米固定等高距生成时会重建目标等高线表。需要可传参的入口时使用 `gis_dem_generate_contour_table`。参见 [等高线脚本](<PGSQL/函数/6DEM/6.3 dem等高线.sql>) 和 [DEM 说明](PGSQL/函数/6DEM/6.DEM.md)。

## 数据库同步与采集

数据库同步工具位于 `DATA/数据库同步/`，从仓库根目录使用模块入口。运行前在 `datasettings.py` 中核对源库、目标库与同步对象。表同步默认可删除目标同名表，`--no-clean` 可跳过删除步骤。

```powershell
python -m pip install -r DATA/数据库同步/requirements.txt
python -m DATA.数据库同步.maindata --help
```

同步配置与流程见 [数据库同步说明](DATA/数据库同步/md_DataSync.md)，启动命令以上面的当前路径为准。高德、天地图 POI 和大疆禁飞区的采集入口见 [DATA 说明](DATA/README.md)。
