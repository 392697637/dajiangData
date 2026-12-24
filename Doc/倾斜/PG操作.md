# PG 操作文件：倾斜摄影障碍网格和路径数据

本文件负责把 WebODM 产出的 DSM、DTM 和模型元数据写入现有 PostgreSQL/PostGIS 库，生成三维障碍网格并刷新路径规划数据。文中的 SQL 面向现有 `public` schema 和 `gis_grid_nodes_<project_id>` 项目网格表。

**核心原则**：不另起 `uav` schema，不新建整套成果归档表，只在现有体系里新增项目和期次两个维度。所有生产操作先写 staging，验收通过后再切换 active。

**文档结构**：正文第 0~10 节，第 1 节"前期准备"、第 2~3 节"入库数据"（建表、导入 staging、切换打标、验收），第 4~9 节是入库后的使用：第 4 节"获取高程数据"按对象分点（4.1）、面（4.2）两类，第 5 节"更新高程数据"把项目 DTM 回写全省底图，第 6~9 节是网格展示、线路规划、建筑数据和其他扩展，第 10 节"辅助"放选源规则、取舍和风险说明，属于配套参考，跑主流程时不需要读。

## 目录

**正文（按执行顺序）**

- [0. 目的与快速执行清单](#0-目的与快速执行清单)
  - [0.1 最终目的和实现效果](#01-最终目的和实现效果)
  - [0.2 操作约定](#02-操作约定)
- [1. 前期准备](#1-前期准备)
  - [1.1 前置数据](#11-前置数据)
  - [1.2 与当前工程的对应关系](#12-与当前工程的对应关系)
    - [1.2.1 `block_mask` 和 `is_flyable` 的约定](#121-block_mask-和-is_flyable-的约定)
- [2. 入库数据](#2-入库数据)
  - [2.1 库和扩展（复用现有）](#21-库和扩展复用现有)
  - [2.2 双表命名规则](#22-双表命名规则)
- [3. DSM / DTM 导入与切换](#3-dsm--dtm-导入与切换)
  - [3.1 raster2pgsql 导入 staging](#31-raster2pgsql-导入-staging)
    - [全流程速查卡](#全流程速查卡)
    - [第 1 步：连接数据库并清理残留 staging（cmd）](#第-1-步连接数据库并清理残留-stagingcmd)
    - [第 2 步：gdalwarp 把 UTM tif 重投影成 4326（cmd）](#第-2-步gdalwarp-把-utm-tif-重投影成-4326cmd)
    - [第 3 步：raster2pgsql 生成 .sql（cmd）](#第-3-步raster2pgsql-生成-sqlcmd)
    - [第 4 步：导入 staging（cmd）](#第-4-步导入-stagingcmd)
    - [第 5 步：判断坐标是否误标（psql）](#第-5-步判断坐标是否误标psql)
    - [第 6 步：兜底修复 gis_dem_fix_srid（通常不会跑到）（psql）](#第-6-步兜底修复-gis_dem_fix_srid通常不会跑到psql)
    - [第 7 步：补表注释与抽样验证（psql）](#第-7-步补表注释与抽样验证psql)
    - [补充：抽样点验证（可调）](#补充抽样点验证可调)
  - [3.2 项目配置登记与双表切换](#32-项目配置登记与双表切换)
    - [3.2.1 函数定义（建一次，永久复用）](#321-函数定义建一次永久复用)
    - [3.2.2 第 8 步：切换成 active（psql）](#322-第-8-步切换成-activepsql)
    - [3.2.3 第 9 步：给网格打 DSM 障碍位（psql）](#323-第-9-步给网格打-dsm-障碍位psql)
    - [3.2.4 生产事务模板](#324-生产事务模板)
    - [3.2.5 回滚](#325-回滚)
  - [3.3 自动入库与事件编排](#33-自动入库与事件编排)
    - [3.3.1 一次自动入库的标准动作](#331-一次自动入库的标准动作)
    - [3.3.2 首次飞 / 重飞 两种场景](#332-首次飞--重飞-两种场景)
  - [3.4 验收](#34-验收)
    - [3.4.1 验收清单](#341-验收清单)
    - [3.4.2 数据库和 active 配置检查](#342-数据库和-active-配置检查)
    - [3.4.3 高程和阻塞位检查](#343-高程和阻塞位检查)
- [4. 获取高程数据](#4-获取高程数据)
  - [4.1 点：高程采样](#41-点高程采样)
    - [4.1.1 统一选源函数 `gis_ground_z()`](#411-统一选源函数-gis_ground_z)
  - [4.2 面：多边形内的最大地物高度](#42-面多边形内的最大地物高度)
- [5. 更新高程数据](#5-更新高程数据)
  - [5.1 统一更新函数 `gis_dem_patch_update()`](#51-统一更新函数-gis_dem_patch_update)
  - [5.2 调用方式](#52-调用方式)
  - [5.3 回滚](#53-回滚)
- [6. 网格加载展示](#6-网格加载展示)
  - [6.1 按视域返回网格](#61-按视域返回网格)
  - [6.2 返回结构与着色](#62-返回结构与着色)
- [7. 倾斜线路规划](#7-倾斜线路规划)
  - [7.1 规划航线](#71-规划航线)
  - [7.2 规划结果与失败处理](#72-规划结果与失败处理)
- [8. 建筑数据](#8-建筑数据)
  - [8.1 建筑成果表（建筑面 + 高度）](#81-建筑成果表建筑面--高度)
  - [8.2 建筑高度清单（DSM 校准）](#82-建筑高度清单dsm-校准)
- [9. 倾斜数据的其他使用扩展](#9-倾斜数据的其他使用扩展)
  - [9.1 单点高程查询（前端鼠标悬停用）](#91-单点高程查询前端鼠标悬停用)
  - [9.2 生成 3D Tiles 给 Cesium 显示真实地形](#92-生成-3d-tiles-给-cesium-显示真实地形)
  - [9.3 施工前的土方量估算](#93-施工前的土方量估算)
  - [9.4 积水/汇水分析](#94-积水汇水分析)
  - [9.5 多期 DSM 对比（变化检测）](#95-多期-dsm-对比变化检测)
- [10. 辅助](#10-辅助)
  - [10.1 高程数据源的选择规则](#101-高程数据源的选择规则)
    - [10.1.1 数据源优先级](#1011-数据源优先级)
    - [10.1.2 高度基准：全系统统一海拔（椭球高），不存在"离地高度"](#1012-高度基准全系统统一海拔椭球高不存在离地高度)
    - [10.1.3 障碍判定为什么能直接比](#1013-障碍判定为什么能直接比)
    - [10.1.4 为什么必须是海拔，不能用"离地高度"](#1014-为什么必须是海拔不能用离地高度)
  - [10.2 高程选源速查](#102-高程选源速查)
  - [10.3 叠加查询与物理覆盖的取舍](#103-叠加查询与物理覆盖的取舍)
  - [10.4 底图更新思路](#104-底图更新思路)
  - [10.5 风险与注意事项](#105-风险与注意事项)

# 0. 目的与快速执行清单

下面的顺序适用于首次入库和重飞更新。将尖括号中的占位符替换成当前任务值。

```text
PROJECT_ID=<32位hex项目ID，与 gis_grid_nodes_ 表名后缀一致，例如 2c95908e958f3b75019593551f520126>
DSM_TIF=<WebODM 输出目录>\odm_dem\dsm.tif
DTM_TIF=<WebODM 输出目录>\odm_dem\dtm.tif
DB_HOST=<数据库地址>
DB_PORT=<数据库端口>
DB_NAME=<数据库名>
DB_USER=<数据库用户>
```

1. 确认数据库已启用 `postgis` 和 `postgis_raster`，并确认项目网格表已经由 `gis_generate_3d_grid()` 生成。
2. 删除同名 staging 表，然后用 `raster2pgsql` 导入 DSM。DTM 有成果时同时导入，缺少 DTM 时保留原有 active DTM 或使用全省 DEM 兜底。
3. 验证 staging 的 SRID、像元分辨率、NoData、切片数量、空间范围和抽样高程。
4. 在数据库事务中执行 `gis_tilt_swap(<PROJECT_ID>, <YYYYMM>)` 和 `gis_mark_dsm_obstacle(<PROJECT_ID>)`（模板见 3.2.4）。任一返回码不是 200 时回滚。
5. 在同一事务中重新执行电子围栏、建筑和其他需要刷新范围的打标函数，然后提交事务。
6. 调用现有 A* 路径函数。路径规划失败时不发送成功事件。
7. 用第 3.4 节的验收清单和 SQL 检查项目区内、项目区外和 NoData 点位，再按第 7 节跑一次航线规划，确认能返回路径。

切换和打标应放在同一个数据库事务中。导入失败或验收不通过时只删除 staging，active 表和线上路径保持原状。

## 0.1 最终目的和实现效果

**最终目的**：把 WebODM 产出的倾斜摄影 DSM 变成可用的三维障碍数据，直接喂给现有路径规划函数，让无人机在真实地形和建筑之上自动算出一条既能飞、又不会撞的航线。

实现效果按 5 个环节展开：

1. **数据入库**
   - 环节：数据入库
   - 效果：按"项目-期次"把 `dsm.tif` 导入栅格表（active / staging 双表），可切换、可回滚
2. **障碍识别**
   - 环节：障碍识别
   - 效果：网格节点高度不高于 DSM 加飞行净空时，写入倾斜摄影位 `block_mask & 8`，与电子围栏（`&1`）、建筑（`&2`）叠加
3. **路径规划**
   - 环节：路径规划
   - 效果：`gis_astar_3d_flight_plan*` 在标记后的三维网格上搜索，自动绕开建筑、围栏和地形凸起
4. **前端展示**
   - 环节：前端展示
   - 效果：Cesium 按 `block_mask` 位着色：围栏、建筑、DSM 障碍、飞行路线分层渲染
5. **自动入库与展示**
   - 环节：自动入库与展示
   - 效果：流程见 3.3（WebODM → staging → active → 重打标 → 前端刷新）

**最终交付物**：一张可直接给 Cesium 渲染的三维障碍网格 + 一条避开所有障碍的飞行航线 JSON。

## 0.2 操作约定

- 项目统一使用 32 位十六进制 `project_id`（满足 `^[0-9a-fA-F]{32}$`）作为唯一标识，会进入表名和动态 SQL，不再使用项目编码。
- 栅格和网格平面坐标统一使用 EPSG:4326，高程单位统一为米。`gis_dem_henan` 的存储 SRID 以实际栅格元数据为准，当前部署通常为 EPSG:32650。
- 垂直基准统一为海拔（椭球高），项目字典里必须注明（正高 / 相对高 / 椭球高），不能混用。高程怎么选源见 10.1。
- `gis_dem_elevation_base()` 返回带 Z 值的 geometry。需要数值高程时必须使用 `ST_Z(...)`，不能直接把函数结果赋给 `double precision`。
- 数据库密码不写入文档、脚本或命令历史。交互执行可以让 `psql` 提示输入密码，自动化执行使用仅当前任务可读的 `PGPASSFILE`。
- 所有批处理命令都应带 `-v ON_ERROR_STOP=1`。任一步失败都要停止，不继续切换 active。

# 1. 前期准备

## 1.1 前置数据

WebODM 下载和成果归档见 [WebODM操作.md](./WebODM操作.md) 第 6 节。本文件从成果已经完成检查、可以进入 PostgreSQL/PostGIS 开始。

开始 PG 操作前需要准备：

1. **`dsm.tif`**
   - 数据：`dsm.tif`
   - 要求：**必须**
   - 用途：按"项目-期次"导入 Raster，生成障碍网格
2. **`dtm.tif`**
   - 数据：`dtm.tif`
   - 要求：推荐。没有 DTM 时可以只切换 DSM，地面高程使用 `public.gis_dem_henan`
   - 用途：按项目导入 Raster，用于项目区精细地面高程；项目区外或 NoData 自动兜底 `public.gis_dem_henan`

**全局约定**：坐标系、垂直基准和密码处理等约定见 0.2；点云核验与质量报告留档见 [WebODM操作.md](./WebODM操作.md)。

建议为每一期成果保存一个入库清单，至少包含 project_id、实际期次、WebODM task ID、DSM/DTM 文件路径、文件 SHA-256、源文件 SRID、垂直基准、质量报告路径和入库操作者。双表模式回滚依赖这份清单中的上一期原始文件。

3D Tiles 文件只由前后端使用，发布方式见 [前后端操作.md](./前后端操作.md) 第 3 节。PG 计算的核心输入是 `dsm.tif`，点云和报告用于检查与追溯。

## 1.2 与当前工程的对应关系

当前后端 `backend/api/path_planning.py` 已调用以下数据库函数：

~~~text
-- 输入项目范围 GeoJSON + 高度范围 + 分辨率，生成 gis_grid_nodes_<project_id> 三维网格表
gis_generate_3d_grid()    

-- 粗网格 A* 寻路，避开电子围栏障碍（block_mask & 1），倾斜新增 block_mask & 8 自动生效
gis_astar_3d_flight_plan()    

-- 建筑精细网格 A* 寻路，避开建筑障碍（block_mask & 2），倾斜新增 block_mask & 8 自动生效
gis_astar_3d_flight_plan_build()    
~~~

已落地的表和规则：

1. **`public.gis_dem_henan`**
   - 现有对象：`public.gis_dem_henan`
   - 说明：全省（或全省/全区范围）DTM/地面高程栅格（**EPSG:32650**，与 10.4 投影回写保持一致）
   - 命名提醒：表名 `henan` 是项目历史遗留（最早为河南省部署），实际部署到其他省份/区域时表名不变，含义以"本项目覆盖的全省/全区粗 DEM 底图"为准
2. **`public.bo_electric_fence`**
   - 现有对象：`public.bo_electric_fence`
   - 说明：电子围栏面
3. **`public.bo_ground_ele`**
   - 现有对象：`public.bo_ground_ele`
   - 说明：地面高程标注
4. **`gis_grid_nodes_<project_id>`**
   - 现有对象：`gis_grid_nodes_<project_id>`
   - 说明：项目级三维网格节点表（UNLOGGED），网格字段和阻塞位定义以 [1.表信息.sql](../../PGSQL/函数/1base/1.表信息.sql) 为准
5. **`gis_dem_elevation_base(geom, dem_table)`**
   - 现有对象：`gis_dem_elevation_base(geom, dem_table)`
   - 说明：DEM 高程统一入口，第二参数可传任意栅格表名

本次倾斜摄影在现有体系上新增以下对象（其余路径规划、电子围栏、建筑打标函数全部沿用）：

1. **`public.gis_tilt_product` 表**：登记项目的 active DSM/DTM 表名、footprint、期次（每项目一行，切换时自动登记，见 3.2.2）
2. **每项目 4 张栅格表**：`gis_dsm_/gis_dtm_<proj>_active/staging`（DSM + DTM 各一张 active、一张 staging）
3. **`gis_ground_z(geom)`**：统一地面高程选源，项目区内走精细 DTM、区外兜底全省 DEM（见 4.1.1）
4. **`gis_mark_dsm_obstacle(...)`**：按项目当前生效 DSM 写倾斜摄影位 `block_mask & 8`（见 3.2.3）
5. **`public.gis_tilt_building` 表**：建筑面 + 标称高度 + DSM 校准高度成果表（见第 8 节）
6. **`gis_tilt_building_refresh(...)`**：按项目整体重写建筑高度成果表（见 8.1）
7. **`gis_building_height_report(...)`**：按项目输出建筑标称高度与 DSM 校准真实高度（见 8.2）
8. **`gis_dem_patch_update(...)`**：可选，把项目 DTM 物理回写全省 gis_dem_henan（见第 5 节）

### 1.2.1 `block_mask` 和 `is_flyable` 的约定

现有网格使用位掩码记录阻塞来源。倾斜摄影 DSM 使用 bit 8，避免和已有地形 bit 4 冲突。

| 位值 | 含义 | 写入方 |
| ---: | --- | --- |
| `1` | 公共电子围栏 | 由现有电子围栏函数写入 |
| `2` | 建筑物 | 由 `gis_mark_buildings` 写入 |
| `4` | 地形或地物障碍 | 由现有地形模块写入 |
| `8` | 倾斜摄影 DSM 障碍 | 由本文 `gis_mark_dsm_obstacle` 写入 |
| `16` | DEM 障碍 | 由现有 DEM 模块写入 |
| `32` | 项目专属电子围栏 | 由现有电子围栏函数写入 |

这张表是全文的唯一位定义：3.2.3（打标）、4.2（前端着色）、5 节（避障）都按它执行，不重复定义。

`block_mask` 记录来源，`is_flyable` 才是 A* 函数使用的综合可飞状态。设置或清除 bit 8 时必须同步维护 `is_flyable`，否则页面上可能有红色障碍而路径仍穿过障碍。建筑和电子围栏函数已经包含这项同步逻辑，DSM 函数也按相同规则执行。

相关现有函数的源码入口如下。

- 网格生成见 [3.1粗三维网格生成.sql](../../PGSQL/函数/2电子围栏/3.1粗三维网格生成.sql)
- 电子围栏打标见 [3.2电子围栏打标记.sql](../../PGSQL/函数/2电子围栏/3.2电子围栏打标记.sql)
- 建筑打标见 [4.2建筑标记.sql](../../PGSQL/函数/4建筑/4.2建筑标记.sql)
- DEM 高程入口见 [6.1DEM.sql](../../PGSQL/函数/6DEM/6.1DEM.sql)

# 2. 入库数据

## 2.1 库和扩展（复用现有）

~~~sql
-- 在目标库中执行。不要在生产环境临时切换到其他数据库。
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS postgis_raster;

SELECT current_database() AS database_name,
       current_user AS login_user,
       PostGIS_Full_Version() AS postgis_version;
~~~

1. **数据库**
   - 项：数据库
   - 现有值：`ktd_lx_test`
2. **连接环境**
   - 开发环境：`192.168.110.6:5432`
   - 测试环境：`192.168.110.15:5432`
   - 正式环境：`101.201.32.79:15432`
   - 数据库名、用户和密码以当前环境配置为准，不在本文固定写死

SRID 和垂直基准不在这里定义，统一按 0.2 的约定执行。

检查当前连接和栅格元数据：

~~~sql
SELECT current_database(), current_user, current_schema();

SELECT r.rid,
       ST_SRID(r.rast) AS srid,
       ST_Width(r.rast) AS width,
       ST_Height(r.rast) AS height,
       ST_ScaleX(r.rast) AS pixel_size_x,
       ST_ScaleY(r.rast) AS pixel_size_y,
       ST_BandNoDataValue(r.rast, 1) AS nodata
FROM public.gis_dem_henan AS r
ORDER BY r.rid
LIMIT 5;
~~~

## 2.2 双表命名规则

每个项目只维护四张表：DSM 两张 + DTM 两张。一张**最终生效**、一张**本次更新待切换**，不做历史多期堆叠，避免数据库膨胀。

~~~text
-- 最终生效表（切换后读这张）
public.gis_dsm_<project_id>_active
public.gis_dtm_<project_id>_active

-- 本次更新临时表（新一期先导入这里，验证通过再切换）
public.gis_dsm_<project_id>_staging
public.gis_dtm_<project_id>_staging
~~~

1. **`<project_id>`**
   - 要素：`<project_id>`
   - 示例：`2c95908e958f3b75019593551f520126`（32位hex）
   - 说明：项目ID，与 `gis_grid_nodes_<project_id>` / `gis_buildings_<project_id>` 表名后缀一致
2. **后缀**
   - 要素：`_active` / `_staging`
   - 说明：`active` 是当前生效表，`staging` 是本次更新的临时表

**期次不进表名**：重飞同一片区域时，staging 导入新成果 → 切换成 active，表名不变；期次只记在 `gis_tilt_product.active_period` 字段里。

示例：

1. **`public.gis_dsm_2c95908e958f3b75019593551f520126_active`**
   - 表名：`public.gis_dsm_2c95908e958f3b75019593551f520126_active`
   - 含义：该项目当前最终生效的 DSM，网格计算读这张
2. **`public.gis_dtm_2c95908e958f3b75019593551f520126_active`**
   - 表名：`public.gis_dtm_2c95908e958f3b75019593551f520126_active`
   - 含义：该项目当前最终生效的 DTM，项目区精细地面高程
3. **`public.gis_dsm_2c95908e958f3b75019593551f520126_staging`**
   - 表名：`public.gis_dsm_2c95908e958f3b75019593551f520126_staging`
   - 含义：该项目本次新入库的临时 DSM，验证通过后切换成 active
4. **`public.gis_dtm_2c95908e958f3b75019593551f520126_staging`**
   - 表名：`public.gis_dtm_2c95908e958f3b75019593551f520126_staging`
   - 含义：该项目本次新入库的临时 DTM

**项目区外廓**（footprint）用一张配置表登记：

建表 SQL 见 [倾斜建表.sql](file:///e:/工作/项目/前端/dajiangData/Doc/倾斜/倾斜建表.sql#L16-L44)：`gis_tilt_product` 每项目一行，记录 `project_id`、`block_code`、`footprint`、`active_period`、`active_table`、`dtm_active_table`、`webodm_task_id`，staging 表名按规则推导（见上）。整个文件执行一次即可（重复执行不报错）。表里的 `active_table`、`footprint` 等字段由 3.2.2 的 `gis_tilt_swap` 自动登记，不需要手工维护。

# 3. DSM / DTM 导入与切换

## 3.1 raster2pgsql 导入 staging

以下命令直接复制粘贴执行（cmd 窗口），所有库名、表名、路径已写死。本节只负责"导进 staging 并验证"：第 1~7 步都在本节，第 8 步（切换 active）和第 9 步（打 DSM 障碍位）在 3.2。

WebODM 输出的 `dsm.tif` / `dtm.tif` 通常是 UTM 米制（如 EPSG:32638）。`raster2pgsql -s 4326` 只改 SRID 标签、不换算坐标值，导入后可能表现为几十万的大数（正常应是 113.x 这类小数），用第 5 步判断、第 6 步在库内修复。

### 全流程速查卡

从原始 tif 到 active 可用，按编号顺序执行。

```text
原始 dsm.tif / dtm.tif (UTM 32638 米制)
   │
   ▼
第 1 步：清残留 staging                          (cmd)
   │
   ▼
第 2 步：gdalwarp 重投影成 4326                   (cmd)
   │
   ▼
第 3 步：raster2pgsql 生成 .sql（读 4326 文件）    (cmd)
   │
   ▼
第 4 步：psql -f 导入 staging                     (cmd)
   │
   ▼
第 5 步：跑范围查询判断坐标                        (psql)
   │
   ├─ 113.x/34.x 小数 → 跳第 7 步
   │
   └─ 仍是大数 → 跑第 6 步兜底
   │
   ▼
第 6 步：兜底修复 gis_dem_fix_srid（通常不会跑到） (psql)
   │
   ▼
第 7 步：补表注释 + 抽样验证                       (psql)
   │
   ▼
第 8 步：gis_tilt_swap 切换成 active（见 3.2）     (psql)
   │
   ▼
第 9 步：gis_mark_dsm_obstacle 打障碍（见 3.2）    (psql)
   │
   ▼
active 表 + 网格 block_mask 已更新，A* 可直接跑
```

### 第 1 步：连接数据库并清理残留 staging（cmd）

~~~cmd
set PGPASSWORD=KtdpostSQL@2026!@#
psql -h 192.168.110.6 -p 5432 -U zhuoyi -d ktd_lx_test -c "DROP TABLE IF EXISTS public.gis_dsm_2c95908e958f3b75019593551f520126_staging; DROP TABLE IF EXISTS public.gis_dtm_2c95908e958f3b75019593551f520126_staging;"
~~~

### 第 2 步：gdalwarp 把 UTM tif 重投影成 4326（cmd）

> 先确认 gdalwarp 路径（一般装 QGIS 或 OSGeo4W 后自带）：
> ```cmd
> where gdalwarp
> dir /b /s "C:\Program Files\QGIS*\bin\gdalwarp.exe"
> dir /b /s "C:\OSGeo4W\bin\gdalwarp.exe"
> ```
> 把下面命令里的 `gdalwarp` 换成查到的全路径。

~~~cmd
gdalwarp -t_srs EPSG:4326 -r bilinear "D:\DJDATA\out\Task-of-2026-09-15T083826897Z-all\odm_dem\dsm.tif" "D:\DJDATA\out\Task-of-2026-09-15T083826897Z-all\odm_dem\dsm_4326.tif"
gdalwarp -t_srs EPSG:4326 -r bilinear "D:\DJDATA\out\Task-of-2026-09-15T083826897Z-all\odm_dem\dtm.tif" "D:\DJDATA\out\Task-of-2026-09-15T083826897Z-all\odm_dem\dtm_4326.tif"
~~~

### 第 3 步：raster2pgsql 生成 .sql（cmd）

> 二选一：
>
> **路径 A（走了第 2 步 gdalwarp）**：文件已是 4326，读 `dsm_4326.tif` / `dtm_4326.tif`，`-s 4326` 是真标签。
>
> **路径 B（没装 GDAL，直接读原始 UTM tif）**：读 `dsm.tif` / `dtm.tif`，`-s 4326` 是假标签（坐标还是 UTM 米制），后面第 6 步函数自动转。

路径 A（tif 已转 4326）：

~~~cmd
raster2pgsql -s 4326 -I -C -M -t 256x256 "D:\DJDATA\out\Task-of-2026-09-15T083826897Z-all\odm_dem\dsm_4326.tif" public.gis_dsm_2c95908e958f3b75019593551f520126_staging > "D:\DJDATA\out\Task-of-2026-09-15T083826897Z-all\odm_dem\gis_dsm_2c95908e958f3b75019593551f520126_staging.sql"
raster2pgsql -s 4326 -I -C -M -t 256x256 "D:\DJDATA\out\Task-of-2026-09-15T083826897Z-all\odm_dem\dtm_4326.tif" public.gis_dtm_2c95908e958f3b75019593551f520126_staging > "D:\DJDATA\out\Task-of-2026-09-15T083826897Z-all\odm_dem\gis_dtm_2c95908e958f3b75019593551f520126_staging.sql"
~~~

路径 B（原始 UTM tif，靠第 6 步库里转）：

~~~cmd
raster2pgsql -s 4326 -I -C -M -t 256x256 "D:\DJDATA\out\Task-of-2026-09-15T083826897Z-all\odm_dem\dsm.tif" public.gis_dsm_2c95908e958f3b75019593551f520126_staging > "D:\DJDATA\out\Task-of-2026-09-15T083826897Z-all\odm_dem\gis_dsm_2c95908e958f3b75019593551f520126_staging.sql"
raster2pgsql -s 4326 -I -C -M -t 256x256 "D:\DJDATA\out\Task-of-2026-09-15T083826897Z-all\odm_dem\dtm.tif" public.gis_dtm_2c95908e958f3b75019593551f520126_staging > "D:\DJDATA\out\Task-of-2026-09-15T083826897Z-all\odm_dem\gis_dtm_2c95908e958f3b75019593551f520126_staging.sql"
~~~

### 第 4 步：导入 staging（cmd）

~~~cmd
set PGPASSWORD=KtdpostSQL@2026!@#

psql -h 192.168.110.6 -p 5432 -U zhuoyi -d ktd_lx_test -f "D:\DJDATA\out\Task-of-2026-09-15T083826897Z-all\odm_dem\gis_dsm_2c95908e958f3b75019593551f520126_staging.sql"

psql -h 192.168.110.6 -p 5432 -U zhuoyi -d ktd_lx_test -f "D:\DJDATA\out\Task-of-2026-09-15T083826897Z-all\odm_dem\gis_dtm_2c95908e958f3b75019593551f520126_staging.sql"
~~~

### 第 5 步：判断坐标是否误标（psql）

~~~sql
SELECT MIN(ST_XMin(ST_ConvexHull(rast))) AS min_x,
       MIN(ST_YMin(ST_ConvexHull(rast))) AS min_y
FROM public.gis_dsm_2c95908e958f3b75019593551f520126_staging;
~~~

- `min_x/min_y` 是 `113.x/34.x` 小数 → 直接跳第 7 步
- 仍是 `72万/385万` 大数 → 跑第 6 步兜底

### 第 6 步：兜底修复 gis_dem_fix_srid（通常不会跑到）（psql）

首次使用先建函数（只建一次，之后每次切项目直接调用）：

函数定义见 [倾斜函数.sql](file:///e:/工作/项目/前端/dajiangData/Doc/倾斜/倾斜函数.sql#L35-L188)：`gis_dem_fix_srid(p_project_id)` 单参数，坐标已是 4326 时直接返回，米制坐标用全省底图 `gis_dem_henan` 的覆盖范围反推 UTM zone 后重投影。

每次使用直接调用（只需传项目 ID，zone 自动探测）：

~~~sql
SELECT * FROM public.gis_dem_fix_srid('2c95908e958f3b75019593551f520126');

-- 函数返回成功后手动跑，作用：
--   VACUUM   = 回收 UPDATE 产生的死元组（8046 片瓦片逐片 UPDATE，旧版本成为死元组占空间不释放）
--   ANALYZE  = 刷新统计信息（新坐标范围、像元值分布），否则后续采样查询可能走错执行计划
-- 不能在函数内执行：函数体是事务块，VACUUM 被 PostgreSQL 硬性禁止（ERR 25001）
VACUUM ANALYZE public.gis_dsm_2c95908e958f3b75019593551f520126_staging;
VACUUM ANALYZE public.gis_dtm_2c95908e958f3b75019593551f520126_staging;
~~~

跑完**重跑一次第 5 步**确认坐标已变成 `113.x/34.x`。

### 第 7 步：补表注释与抽样验证（psql）

~~~sql
COMMENT ON TABLE public.gis_dsm_2c95908e958f3b75019593551f520126_staging IS '该项目当前期次的 DSM staging，含建筑、树冠和屋顶';
COMMENT ON TABLE public.gis_dtm_2c95908e958f3b75019593551f520126_staging IS '该项目当前期次的 DTM staging，表示裸地面高程';
ANALYZE public.gis_dsm_2c95908e958f3b75019593551f520126_staging;
ANALYZE public.gis_dtm_2c95908e958f3b75019593551f520126_staging;

-- 先查栅格真实范围（判断坐标是否已修正）：min_lon≈113.x / min_lat≈34.x 为正确
SELECT 'DSM' AS layer,
       MIN(ST_XMin(ST_ConvexHull(rast)))::numeric(10,6) AS min_lon,
       MAX(ST_XMax(ST_ConvexHull(rast)))::numeric(10,6) AS max_lon,
       MIN(ST_YMin(ST_ConvexHull(rast)))::numeric(10,6) AS min_lat,
       MAX(ST_YMax(ST_ConvexHull(rast)))::numeric(10,6) AS max_lat
FROM public.gis_dsm_2c95908e958f3b75019593551f520126_staging
UNION ALL
SELECT 'DTM',
       MIN(ST_XMin(ST_ConvexHull(rast))),
       MAX(ST_XMax(ST_ConvexHull(rast))),
       MIN(ST_YMin(ST_ConvexHull(rast))),
       MAX(ST_YMax(ST_ConvexHull(rast)))
FROM public.gis_dtm_2c95908e958f3b75019593551f520126_staging;

-- 抽样：返回 ~99.7849 说明采样链路通（113.475/34.816 落在上面查到的范围内，函数默认保留 4 位小数）
SELECT ST_Z(public.gis_dem_elevation_base(
  ST_SetSRID(ST_MakePoint(113.475, 34.816), 4326),
  'public.gis_dsm_2c95908e958f3b75019593551f520126_staging'));
~~~

### 补充：抽样点验证（可调）

抽样点验证 DSM 和 DTM 的高程范围。`ST_Value()` 返回 `NULL` 表示 NoData 或没有命中栅格，不能把它当成 0 米。

~~~sql
WITH sample AS (
  SELECT ST_SetSRID(ST_Point(<lon>, <lat>), 4326) AS geom
)
SELECT ST_Z(public.gis_dem_elevation_base(s.geom, 'public.gis_dsm_2c95908e958f3b75019593551f520126_staging')) AS dsm_z,
       ST_Z(public.gis_dem_elevation_base(s.geom, 'public.gis_dtm_2c95908e958f3b75019593551f520126_staging')) AS dtm_z
FROM sample AS s;
~~~

必须确认 SRID、像元大小、NoData、范围和抽样高程。坐标误标时按上面第 6 步在库内 `ST_Transform` 重投影，不要只改 SRID 标签。验证不通过时删除 staging，active 表不做修改。

## 3.2 项目配置登记与双表切换

staging 表验证通过后，在本节完成切换和打标：第 8 步把 staging 切成 active，第 9 步给网格打 DSM 障碍位，生产环境用 3.2.4 的事务模板一起提交。**DSM 永远切换；DTM 是否切换由函数自动探测 staging 表是否存在**——没生成 dtm staging 时旧 active 保持不动，避免把还有效的 DTM 表 DROP 掉。

### 3.2.1 函数定义（建一次，永久复用）

函数定义见 [倾斜函数.sql](file:///e:/工作/项目/前端/dajiangData/Doc/倾斜/倾斜函数.sql#L205-L366)：`gis_tilt_swap(p_project_id, p_active_period, p_webodm_task_id)`，校验 staging 后切换成 active，并自动登记 `gis_tilt_product`。

### 3.2.2 第 8 步：切换成 active（psql）

~~~sql
SELECT * FROM public.gis_tilt_swap(
  '2c95908e958f3b75019593551f520126',
  '202609',
  'task-2026-09-15T083826897Z'
);
-- 返回示例： code=200  msg="project=2c95908e958f3b75019593551f520126 DSM 已切为 public.gis_dsm_2c95908e958f3b75019593551f520126_active；DTM 未动（无 staging）；footprint 已自动取自栅格"
~~~

`raster2pgsql -I` 会在 staging 导入时创建栅格 GiST 索引，`gis_tilt_swap` 会在切换前检查并补建缺失的 `rast` GiST 索引，再通过重命名保留该索引。切换完成后仍应确认 active 表的索引有效，避免单点 `ST_Value` 退化为全表扫描。

```sql
SELECT
    indexrelid::regclass AS index_name,
    indisvalid,
    indisready,
    pg_get_indexdef(indexrelid) AS index_definition
FROM pg_index
WHERE indrelid =
      'public.gis_dsm_2c95908e958f3b75019593551f520126_active'::regclass;
```

如果没有看到 `USING gist (rast)`，在非事务环境中单独执行：

```sql
CREATE INDEX CONCURRENTLY IF NOT EXISTS gis_dsm_2c959_rast_gix
ON public.gis_dsm_2c95908e958f3b75019593551f520126_active
USING GIST (rast);

ANALYZE public.gis_dsm_2c95908e958f3b75019593551f520126_active;
```

省略期次时可以使用兼容的一参数入口，等价于只切换 DSM、不登记新期次。

### 3.2.3 第 9 步：给网格打 DSM 障碍位（psql）

~~~sql
SELECT * FROM public.gis_mark_dsm_obstacle('2c95908e958f3b75019593551f520126', 15);
~~~

函数定义见 [倾斜函数.sql](file:///e:/工作/项目/前端/dajiangData/Doc/倾斜/倾斜函数.sql#L675-L810)：`gis_mark_dsm_obstacle(p_project_id, p_clearance)`，按 `alt <= dsm_z + clearance` 把体素写入 `block_mask & 8` 并同步 `is_flyable`。判定为什么可以直接比较海拔、不需要换算离地高度，见 10.1；位定义见 1.2.1。

**前提：网格表已存在。** `gis_grid_nodes_<project_id>` 由现有函数 `gis_generate_3d_grid` 生成，函数定义在 `PGSQL/函数/2电子围栏/3.1粗三维网格生成.sql`（本库尚未部署时先整体执行该文件创建函数）。函数建好后按项目 footprint 生成网格（海拔 95~155 米、间距 20 米），再跑上面的打标：

~~~sql
SELECT * FROM public.gis_generate_3d_grid(
  '2c95908e958f3b75019593551f520126',
  '{"type":"Polygon","coordinates":[[[113.467644946,34.810705092],[113.467644946,34.821653029],[113.482335711,34.821653029],[113.482335711,34.810705092],[113.467644946,34.810705092]]]}',
  95, 155, 20);
~~~

### 3.2.4 生产事务模板

生产更新时把切换和打标放进同一个事务，任一函数返回码不是 200 就回滚，不要继续调用路径规划。

~~~sql
BEGIN;
SELECT * FROM public.gis_tilt_swap('2c95908e958f3b75019593551f520126', '202609');
SELECT * FROM public.gis_mark_dsm_obstacle('2c95908e958f3b75019593551f520126', 15);
-- 继续执行电子围栏和建筑打标，确认各函数返回 200 后提交
COMMIT;
~~~

### 3.2.5 回滚

双表模式不保留历史栅格表，回滚依赖成果归档中的上一期文件。回滚前先停止该项目的自动入库任务，避免新任务覆盖 staging。

~~~text
1. 从文件系统或对象存储取回上一期 dsm.tif、dtm.tif 和期次信息
2. 重新执行 3.1 导入到 staging，并按 3.4 完整验收
3. 执行 `gis_tilt_swap(project_id, previous_period)`
4. 重跑 `gis_mark_dsm_obstacle`、电子围栏、建筑打标和路径规划
5. 确认前端已经收到新的 `tilt:block.swap` 事件后，再恢复自动入库任务
~~~

## 3.3 自动入库与事件编排

把 3.1、3.2 和第 7 节串成后端可自动执行的流程。手工逐步操作时不需要看本节。

**触发时机**：无人机飞回来 → WebODM 处理成倾斜成果（DSM / 点云 / 3D Tiles）→ 自动触发本流程。不是定期重飞。

### 3.3.1 一次自动入库的标准动作

~~~text
1. WebODM 任务完成回调或后端轮询到 SUCCESS 状态
2. 下载新一期 dsm.tif、可选的 dtm.tif、质量报告和成果清单
3. 用项目锁串行执行，删除旧 staging，再由 raster2pgsql 写入新 staging
4. 验证切片数、SRID、分辨率、范围、NoData 和抽样高程。失败则删除 staging 并告警，active 表不动
5. 在同一个数据库事务中执行 `gis_tilt_swap(project_id, active_period)`
6. 调用 `gis_mark_dsm_obstacle(project_id, clearance)` 重写 block_mask & 8，并同步 is_flyable
7. 按现有工程顺序重跑电子围栏和建筑打标，再调用 `gis_astar_3d_flight_plan*`
8. 所有数据库步骤成功后广播 `tilt:block.swap` 事件，事件包含 project_id、active_period 和网格表名
9. 前端收到事件后重新调用 `/api/dji/grid/cells` 或现有网格接口，刷新 Cesium 网格和航线
~~~

### 3.3.2 首次飞 / 重飞 两种场景

1. **首次飞（项目没历史 active）**：正常走 3.1 / 3.2，`gis_tilt_swap` 内部的 DROP 因表不存在自动跳过，`gis_tilt_product` 走 INSERT 新行
2. **重飞同一片区域**：`gis_tilt_swap` 的 DROP + RENAME 正常执行，`gis_tilt_product` 走 ON CONFLICT 更新，表名不变，只更新 `active_period` 和 `footprint`
3. **staging 验证不通过**：直接 DROP staging，active 表保持不动，业务不中断

## 3.4 验收

导入、切换和打标完成后，按下面对应项逐条验收。

### 3.4.1 验收清单

清单第 6、8、9 条要跑航线才能验，见第 7 节。

~~~text
1. postgis / postgis_raster 扩展已启用
2. 新一期 DSM Raster SRID、分辨率、范围和高程检查通过
3. public.gis_tilt_product 已有该项目记录，active_table 指向新一期
4. gis_ground_z(geom) 在项目区内/区外/NoData 三种场景都能返回正确高程
5. gis_mark_dsm_obstacle() 能把 block_mask & 8 写入 gis_grid_nodes_<project_id>，并同步 is_flyable
6. gis_astar_3d_flight_plan() 能基于更新后的 is_flyable 返回路径
7. 切换期次后旧 block_mask & 8 已被清理，不会残留
8. gis_astar_3d_flight_plan() 返回 code=200，航线不穿过 block_mask & 8 体素
9. 航线已写入 gis_flight_paths，按 smooth_waypoints 能复现
10. staging 失败时 active 表保持不动，业务不中断
~~~

### 3.4.2 数据库和 active 配置检查

~~~sql
SELECT extname
FROM pg_extension
WHERE extname IN ('postgis', 'postgis_raster')
ORDER BY extname;

SELECT project_id,
       block_code,
       active_period,
       active_table,
       dtm_active_table,
       ST_SRID(footprint) AS footprint_srid,
       ST_IsValid(footprint) AS footprint_valid
FROM public.gis_tilt_product
WHERE project_id = '2c95908e958f3b75019593551f520126'
  AND block_code = 'default';

SELECT to_regclass('public.gis_dsm_2c95908e958f3b75019593551f520126_active') AS dsm_active,
       to_regclass('public.gis_dtm_2c95908e958f3b75019593551f520126_active') AS dtm_active,
       to_regclass('public.gis_grid_nodes_2c95908e958f3b75019593551f520126') AS grid_table;
~~~

`dsm_active`、`gis_tilt_product.active_table` 和网格表都必须存在。`footprint_srid` 必须为 4326 且 `footprint_valid` 为 true。

### 3.4.3 高程和阻塞位检查

~~~sql
-- 项目区内点取 footprint 的内点，项目区外点写死 113.4600/34.8000（在项目 DSM 范围外）。若要验证 NoData，把 outside 坐标换成已知空洞点。
WITH sample AS (
  SELECT
    ST_PointOnSurface(footprint) AS inside_geom,
    ST_SetSRID(ST_Point(113.4600, 34.8000), 4326) AS outside_geom
  FROM public.gis_tilt_product
  WHERE project_id = '2c95908e958f3b75019593551f520126' AND block_code = 'default'
)
SELECT public.gis_ground_z(inside_geom) AS inside_ground_z,
       public.gis_ground_z(outside_geom) AS outside_ground_z
FROM sample;

SELECT block_mask,
       is_flyable,
       COUNT(*) AS node_count
FROM public.gis_grid_nodes_2c95908e958f3b75019593551f520126
GROUP BY block_mask, is_flyable
ORDER BY block_mask;

SELECT COUNT(*) AS inconsistent_flyable_rows
FROM public.gis_grid_nodes_2c95908e958f3b75019593551f520126
WHERE is_flyable IS DISTINCT FROM (COALESCE(block_mask, 0) = 0);

SELECT COUNT(*) AS dsm_nodes,
       COUNT(*) FILTER (WHERE is_flyable = false) AS dsm_blocked_nodes
FROM public.gis_grid_nodes_2c95908e958f3b75019593551f520126
WHERE (COALESCE(block_mask, 0) & 8) <> 0;
~~~

`inconsistent_flyable_rows` 应为 0。若切换后旧区域仍有 bit 8，检查 `gis_mark_dsm_obstacle` 是否对完整项目网格执行过清理，再重跑路径规划。

# 4. 获取高程数据

本节只放读取高程数据的操作，按对象分两类：点（4.1 单个点位高程）、面（4.2 多边形范围内的地物高程）。把精细 DTM 写回全省底图属于更新操作，见第 5 节；选源规则、方案取舍和风险说明见第 10 节。

## 4.1 点：高程采样

数据进库后"某个点多高"的统一取数层。3.2.3 的障碍判定、9.1 的前端鼠标悬停查询都走这里；建筑相关的成果表和高度校准见第 8 节。

**不再新建 `uav_dsm_height()`**。底层采样函数复用现有的 `gis_dem_elevation_base`：

~~~sql
public.gis_dem_elevation_base(p_geom geometry, p_dem_table text, p_scale integer DEFAULT 4)
~~~

该函数返回带 Z 值的 geometry（高程默认保留 4 位小数，传 `p_scale` 可调）。点位必须落在该项目的 DSM/DTM 覆盖范围内（本项目为 113.4676~113.4823 / 34.8107~34.8217），范围外的点函数兜底返回 Z=0。例如：

~~~sql
SELECT ST_Z(public.gis_dem_elevation_base(
  ST_SetSRID(ST_Point(113.475, 34.816), 4326),
  'public.gis_dsm_2c95908e958f3b75019593551f520126_active'
)) AS elevation_m;
~~~

### 4.1.1 统一选源函数 `gis_ground_z()`

调用方永远只调这一个函数，不用关心"这个点在不在项目区内"：

函数定义见 [倾斜函数.sql](file:///e:/工作/项目/前端/dajiangData/Doc/倾斜/倾斜函数.sql#L381-L420)：`gis_ground_z(p_geom)`，项目区内走精细 DTM，区外或 NoData 兜底全省 `gis_dem_henan`。

## 4.2 面：多边形内的最大地物高度

给一个任意多边形（比如用户在 Cesium 里画的勘察范围），返回范围内的最高地物海拔。取数走 4.1 的同一条链路，不新增数据。

```sql
-- 给一个任意多边形（比如用户画的勘察范围），返回范围内的最高屋顶 Z
SELECT
  ST_Z(public.gis_dem_elevation_base(
    ST_PointOnSurface(ST_GeomFromText('POLYGON((113.4700 34.8130,113.4700 34.8170,113.4750 34.8170,113.4750 34.8130,113.4700 34.8130))', 4326)),
    (SELECT active_table FROM public.gis_tilt_product
      WHERE project_id = '2c95908e958f3b75019593551f520126' AND block_code = 'default')
  )) AS max_dsm_z;
```

- **场景**：用户在前端画一块"我想看这片区域最高多高"，直接返回最高点海拔
- **注意**：这里取的是多边形内代表性点的高程；要精确的"多边形内最大值"，用 `ST_Clip` + `ST_SummaryStats`（参考 8.2 建筑高度函数里的写法）

# 5. 更新高程数据

本节只放把精细 DTM 写回全省底图的操作，读高程见第 4 节。

> 这是可选的反向方案：把精细 DTM 物理回写到 `gis_dem_henan` 对应范围（表名 `henan` 为历史遗留，不代表部署区域一定是河南，见 1.2 节命名提醒）。方案取舍见 10.3，风险见 10.5。

## 5.1 统一更新函数 `gis_dem_patch_update()`

函数定义见 [倾斜函数.sql](file:///e:/工作/项目/前端/dajiangData/Doc/倾斜/倾斜函数.sql#L826-L991)：`gis_dem_patch_update(p_project_id, p_buffer_m, p_do_backup)`，把项目 DTM 重采样后覆盖到全省 `gis_dem_henan` 对应范围，事务内校验失败自动回滚。

## 5.2 调用方式

~~~sql
-- 先在事务外确认返回的备份表名，再执行后续校验
SELECT * FROM public.gis_dem_patch_update('2c95908e958f3b75019593551f520126', 5, true);
-- 返回 code=200，msg 里包含被覆盖行数和备份表名
~~~

执行前检查 `gis_dem_henan` 的 SRID、分辨率和备份磁盘空间。函数只覆盖与项目范围相交的现有切片，不会自动扩展全省栅格边界。

## 5.3 回滚

~~~sql
-- 假设返回的备份表名是 gis_dem_henan_bak_2c95908e958f3b75019593551f520126_20261211153000。
-- 备份表中的 rid 是本次更新前被影响的完整切片集合。
BEGIN;

-- 1. 删除这些 rid 的当前切片，避免主键冲突
DELETE FROM public.gis_dem_henan AS h
WHERE h.rid IN (
  SELECT b.rid
  FROM public.gis_dem_henan_bak_2c95908e958f3b75019593551f520126_20261211153000 AS b
);

-- 2. 从备份表插回
INSERT INTO public.gis_dem_henan(rid, rast)
SELECT rid, rast FROM public.gis_dem_henan_bak_2c95908e958f3b75019593551f520126_20261211153000;

COMMIT;

-- 3. 验收通过后删除备份表
DROP TABLE public.gis_dem_henan_bak_2c95908e958f3b75019593551f520126_20261211153000;
~~~

# 6. 网格加载展示

网格表建好、障碍位也打完（3.2.3，位定义见 1.2.1）之后，前端要先看到这张网格，才知道哪里飞不过去。这一节只讲怎么把 `gis_grid_nodes_<project_id>` 取出来交给 Cesium，不涉及规划。

## 6.1 按视域返回网格

后端使用 `gis_get_project_grid` 按项目、视域和高度分页返回，不能一次把整张表拉到浏览器：

~~~sql
SELECT *
FROM public.gis_get_project_grid(
    $1,             -- project_id
    $2, $3, $4, $5, -- min_lon, min_lat, max_lon, max_lat
    $6, $7,         -- min_z, max_z，可传 NULL
    false,          -- false 返回全部网格，true 只返回 block_mask 非零网格
    $8,             -- limit，函数上限 20000
    $9              -- offset
);
~~~

`false` 会返回倾斜网格生成的全部节点，包括 `block_mask = 0` 的可飞节点。函数返回 `lon`、`lat`、`alt`、`block_mask`、`is_flyable` 和带 Z 值的 `geom_geojson`，前端可以直接转换成 Cesium 的点或立方体中心。

`total_count` 是当前过滤条件下的总节点数，前端根据 `limit` 和 `offset` 继续分页。项目级粗网格表已有 `geom` GiST 索引，视域条件使用 `g.geom && bbox`，包含全部高度层。

## 6.2 返回结构与着色

~~~json
{
  "project": "2c95908e958f3b75019593551f520126",
  "gridTable": "gis_grid_nodes_2c95908e958f3b75019593551f520126",
  "blocks": [
    {"block": "default", "period": "202609", "table": "public.gis_dsm_2c95908e958f3b75019593551f520126_active"}
  ],
  "cells": [
    {"x": 0, "y": 0, "z": 60, "block_mask": 8, "is_flyable": false},
    {"x": 1, "y": 0, "z": 60, "block_mask": 10, "is_flyable": false}
  ]
}
~~~

前端按 `block_mask` 逐位判定颜色。完整位定义见 1.2.1，前端至少要处理下面这四位：

| `block_mask` | 显示 | 写入方 |
| --- | --- | --- |
| `&1` | 电子围栏 | `3.2电子围栏打标记.sql` |
| `&2` | 建筑 | `4.2建筑标记.sql` |
| `&8` | 倾斜 DSM 障碍 | `gis_mark_dsm_obstacle` |
| `&16` | DEM 障碍 | 现有 DEM 模块 |

只有 `is_flyable = false` 的体素才画成障碍色；飞行路径由航线 JSON 单独绘制，不写回网格表。

# 7. 倾斜线路规划

DSM 障碍位 `block_mask & 8` 已经在 3.2.3 写完（位定义见 1.2.1）。本期倾斜不再新建 `grid_cell`、`cost_layer`、`obstacle` 这些表，本节只负责把现有 A* 函数跑起来。

## 7.1 规划航线

障碍位写完后，直接调用现有 A* 函数即可，不需要为倾斜新增规划入口。

**单段规划（主力，常用这个）**

~~~sql
SELECT code, msg, total_distance, smooth_waypoints
FROM public.gis_astar_3d_flight_plan(
  113.4690, 34.8115, 120,   -- 起点：经度、纬度、海拔(米)
  113.4810, 34.8208, 120,   -- 终点：经度、纬度、海拔(米)
  120,                      -- p_safe_altitude 巡航安全高度（绝对海拔）
  0,                        -- p_height_mode 高度模式，默认 0
  TRUE,                     -- p_force_gen 强制重算，不复用已有结果
  '2c95908e958f3b75019593551f520126',
  'admin'
);
~~~

- 网格来源就是 3.2.3 打标的那张 `gis_grid_nodes_<project_id>`，`block_mask & 8` 直接参与避障
- 返回 `code = 200` 才算规划成功，航线同时写入 `gis_flight_paths`
- 单段 5km 以内走这个函数；更长航线由 `gis_flight_paths_plan` 按多个航点分段调用

**建筑精细规划（可选，需要贴着建筑绕行时用）**

~~~sql
SELECT code, msg, total_distance, smooth_path_line
FROM public.gis_astar_3d_flight_plan_build(
  113.4690, 34.8115, 120,
  113.4810, 34.8208, 120,
  120, 0,
  '2c95908e958f3b75019593551f520126',
  'admin',
  FALSE                     -- p_drop_fine_grid=FALSE，保留精细网格表供前端绘制
);
~~~

这个函数内部走三步：

1. 先调同一个粗规划 `gis_astar_3d_flight_plan`，**这一步已经避开 `block_mask & 8` 的 DSM 障碍**
2. 在粗航线走廊内、安全高度上下 1 米范围生成 20 米精细网格，只重打围栏位和建筑位
3. 在精细网格上重规划，得到贴着建筑走的航点

因为精细网格只覆盖粗航线走廊，DSM 障碍在第一步就绕开了，第二步不需要也不会再打 bit8。

## 7.2 规划结果与失败处理

~~~sql
-- 取该项目最近一条成功航线
SELECT id, project_id, safe_altitude, total_distance,
       smooth_waypoints,
       ST_AsGeoJSON(smooth_path_line) AS line_geojson
FROM public.gis_flight_paths
WHERE project_id = '2c95908e958f3b75019593551f520126'
  AND del_flag = false
ORDER BY id DESC
LIMIT 1;
~~~

规划失败时按下面几条排查：

1. `code` 不是 200 时不会写入 `gis_flight_paths`，前端不能把直线结果当成避障航线
2. 起点或终点落在障碍体素里会直接失败，先把起降点挪到 `is_flyable = true` 的位置
3. 安全高度必须高于项目区最高屋顶，否则整条航线都被 DSM 位挡住
4. 重飞切换 active 之后必须重跑 `gis_mark_dsm_obstacle` 再规划，否则用的还是上一期的障碍

# 8. 建筑数据

倾斜 DSM 除了写障碍位，还能反推建筑真实高度。这一节复用现有 `gis_buildings_<project_id>` 和当前 active DSM，不改 `gis_mark_buildings`，也不参与避障打标。

## 8.1 建筑成果表（建筑面 + 高度）

从现有矢量建筑表 `gis_buildings_<project_id>` 取出**建筑面**，配上矢量里的**标称高度**和 DSM 反推的**真实高度**，一次性落成成果表 `public.gis_tilt_building`。前端直接读这张表拿面 + 高度渲染，不用每次现算。

**建表（只建一次，永久复用）**：

表定义见 [倾斜建表.sql](file:///e:/工作/项目/前端/dajiangData/Doc/倾斜/倾斜建表.sql#L52-L79)：`gis_tilt_building` 存项目建筑面及其高度，字段为 `project_id`、`active_period`、`building_id`、`height_nominal`（矢量标称）、`ground_z`（地面海拔）、`roof_z`（DSM 屋顶海拔）、`height_real`（`roof_z - ground_z`）、`geom`（建筑面 EPSG:4326），唯一键 `(project_id, building_id)`，含 GiST 空间索引。整个文件执行一次即可（重复执行不报错）。

**每次刷新（重飞切换 active 后重跑，按项目整体重写，不残留已拆除建筑）**：

```sql
SELECT * FROM public.gis_tilt_building_refresh('2c95908e958f3b75019593551f520126');
-- 返回 code=200，count 为写入的建筑数量
```

函数定义见 [倾斜函数.sql](file:///e:/工作/项目/前端/dajiangData/Doc/倾斜/倾斜函数.sql#L511-L659)：`gis_tilt_building_refresh(p_project_id)`，先按 `project_id` 删除旧记录再整体插入；`roof_z` 取建筑面范围内 `ST_Clip + ST_SummaryStats` 的 max（无覆盖时回退中心点 DSM 采样），`ground_z` 走 `gis_ground_z`（区内 DTM、区外兜底全省 DEM）。

**取用示例（前端取建筑面 + 高度）**：

```sql
SELECT building_id, height_nominal, height_real, geom
FROM public.gis_tilt_building
WHERE project_id = '2c95908e958f3b75019593551f520126'
ORDER BY height_real DESC NULLS LAST;
```

## 8.2 建筑高度清单（DSM 校准）

按"项目"一次性拉出所有建筑的**标称高度**和**DSM 反推真实高度**，用于校验矢量数据里 `height` 不准的部分。不落表、只想看一眼结果时用这个。

```sql
SELECT * FROM public.gis_building_height_report('2c95908e958f3b75019593551f520126');
```

函数定义见 [倾斜函数.sql](file:///e:/工作/项目/前端/dajiangData/Doc/倾斜/倾斜函数.sql#L434-L494)：`gis_building_height_report(p_project_id)`，一次输出全部建筑的标称高度、DSM 反推高度和差值。

典型用法：

1. 找出最高的几栋建筑，核对矢量数据是否漏了层数
2. 找出 `height_real` 为 NULL 的建筑（DSM 没覆盖到的），检查 footprint 或栅格导入范围

# 9. 倾斜数据的其他使用扩展

除了写 `block_mask & 8` 障碍位之外，同一套 DSM / DTM 栅格还可以支撑以下扩展场景，全部**复用现有 active 表**，不需要重新导入。

## 9.1 单点高程查询（前端鼠标悬停用）

```sql
-- 前端 Cesium 鼠标移动时，把经纬度传给后端，返回该点的地面 Z 和屋顶 Z
SELECT
  public.gis_ground_z(ST_SetSRID(ST_MakePoint(<lon>, <lat>), 4326)) AS ground_z,
  ST_Z(public.gis_dem_elevation_base(
    ST_SetSRID(ST_MakePoint(<lon>, <lat>), 4326),
    (SELECT active_table FROM public.gis_tilt_product
      WHERE project_id = '2c95908e958f3b75019593551f520126' AND block_code = 'default')
  )) AS dsm_z;
```

- **ground_z**：该点的地面海拔（区内走 DTM，区外兜底全省 DEM）
- **dsm_z**：该点的屋顶/地物海拔（DSM）
- **差值**：`dsm_z - ground_z` = 该点的"地物高度"，前端可以拿来画柱状图、标注

## 9.2 生成 3D Tiles 给 Cesium 显示真实地形

- **思路**：把项目 active DSM 栅格转成 Cesium 能直接吃的 quantized-mesh 或 3D Tiles
- **工具**：`gdal2tiles`、`tippecanoe`、自建 PostGIS → glTF 管道
- **好处**：前端 Cesium 飞行时能看到真实屋顶起伏，不只是网格点标记
- **复用资源**：直接读 `gis_dsm_<project_id>_active`，不用重新跑 WebODM

## 9.3 施工前的土方量估算

```sql
-- 给定一个施工范围多边形，用 active DTM 算平均地面海拔
-- 与设计标高比较，得出挖方/填方量
WITH patch AS (
  SELECT ST_SetSRID(ST_GeomFromText('<施工范围 WKT>'), 4326) AS geom
)
SELECT
  ST_Area((ST_Transform(p.geom, 32650))) AS area_m2,
  (SELECT AVG((ss).mean)
   FROM (SELECT ST_SummaryStats(ST_Clip(r.rast, 1, p.geom, true), 1, true) AS ss
         FROM public.gis_dtm_<project_id>_active r, patch p
         WHERE r.rast && p.geom) t) AS avg_ground_z
FROM patch p;
```

- **场景**：无人机飞一次拿到高精度 DTM，给施工方算土方
- **注意**：这里 DTM 是"裸地面"，不含建筑/树冠，正适合算土方

## 9.4 积水/汇水分析

- **思路**：用 active DTM 跑 PostGIS 的 `ST_TPI`（地形位置指数）或自建流向分析
- **场景**：找出项目区内的洼地、汇水线，给排水设计提供依据
- **复用**：DTM 栅格已入库，直接 SQL 跑，不用额外数据

## 9.5 多期 DSM 对比（变化检测）

- **现状**：当前设计是"每块只有 active 一张表"，**多期历史不保留**
- **如果以后要做变化检测**（比如"这次飞跟上次飞哪里变了"）：
  1. 在 `gis_tilt_swap` 切换前，把旧 active DSM 备份到 `gis_dsm_<project_id>_bak_<period>`
  2. 切换完成后跑 `ST_MapAlgebra(new.rast, old.rast, '[rast1.val] - [rast2.val]')` 算差值栅格
  3. 差值大于阈值的区域 = 新变化（新建建筑、拆楼、树冠变化）
- **当前不做**：这是有需求时的扩展方向，不在本期落地范围内

以上 9.1 ~ 9.5 全部复用现有 `gis_dsm_<project_id>_active` / `gis_dtm_<project_id>_active` 两张表，不需要新增导入流程。哪一个先用就先做哪一个，函数风格跟 3.2 / 第 7 节 / 第 8 节 / 4.1 保持一致（`gis_drop_function` + 头部注释块 + `gis_error_log`）。

# 10. 辅助

第 4、5 节只讲怎么取数、怎么写回；本节放这些操作背后的规则、取舍和风险，跑流程时不用读。

## 10.1 高程数据源的选择规则

### 10.1.1 数据源优先级

1. **项目区内**：用精细 DTM（`gis_dtm_<project>_active`），厘米级精度
2. **项目区外 或 区内 DTM 是 NoData**：兜底走全省粗 DEM（`public.gis_dem_henan`），米级精度
3. **不物理覆盖 `gis_dem_henan`**：全省底图保持不变，项目区的精细高程独立存表

### 10.1.2 高度基准：全系统统一海拔（椭球高），不存在"离地高度"

网格点、DSM、DTM 和 `gis_ground_z` 全部走同一套海拔，不做"离地高度"换算。

1. **网格点 `n.alt`**
   - 来源：`gis_generate_3d_grid` 从传入 GeoJSON 面外包框的 `(最小经度, 最小纬度)` 起，高度方向从 0 米（海平面）按 `p_resolution` 步长向上叠
   - 含义：网格点的**绝对海拔**，z=0 就是海平面，不是"离地高度"
2. **DSM 像元 `dsm_z`**
   - 来源：WebODM 输出的 `dsm.tif`
   - 含义：该处屋顶/树冠/地物的**绝对海拔**
3. **DTM 像元 / `gis_ground_z`**
   - 来源：WebODM 输出的 `dtm.tif` 或全省 `gis_dem_henan`
   - 含义：该处裸地面的**绝对海拔**

### 10.1.3 障碍判定为什么能直接比

```
n.alt（网格点海拔） <= dsm_z（屋顶海拔） + clearance（净空）
```

左右两边都是海拔，直接比较就是净距离，不需要再减地面高。举例（丘陵区，地面海拔 80 米，20 米建筑，屋顶海拔 100 米，clearance 15 米）：

- 网格点 alt=90（海拔 90 米，物理上在建筑内部）
- dsm_z=100（屋顶海拔）
- 判断：`90 <= 100 + 15 = 115` → 命中，标障碍

### 10.1.4 为什么必须是海拔，不能用"离地高度"

1. 多片飞行区地面海拔不同（A 区地面 50 米，B 区地面 500 米），网格用"离地高度"时 z=100 在 A 区是海拔 150，在 B 区是海拔 600，跨区 A* 航线会撞地/撞山
2. DSM/DTM 栅格本身就是海拔栅格，拿来直接跟网格 `alt` 比，一次换算都不用做
3. 现有 `gis_dem_elevation_base` / `gis_ground_z` 也都是海拔，整条链路同基准

## 10.2 高程选源速查

1. **还没飞过的项目区**：自动走全省 DEM（无需手动判断）
2. **已飞过的项目区内**：自动走精细 DTM（无需手动判断）
3. **已飞过的项目区内 DSM**：用 `gis_dem_elevation_base(geom, active_table)` 取当前生效 DSM
4. **想知道某点的最终地面高程**：直接调 `gis_ground_z(geom)`，自动选源

## 10.3 叠加查询与物理覆盖的取舍

1. **叠加查询（4.1 已实现）**
   - 优点：不污染全省 DEM，回滚零成本
   - 缺点：调用方需切到 `gis_ground_z()` 才享受到精细数据
2. **物理覆盖（第 5 节）**
   - 优点：现有所有读 `gis_dem_henan` 的函数无需改动，自动生效
   - 缺点：**不可逆**，更新前必须备份被覆盖范围；不同分辨率需要重采样
   - **读取规则**：`gis_ground_z()` 在项目区内优先读取精细 DTM，因此物理覆盖不会改变 `gis_ground_z()` 的结果

## 10.4 底图更新思路

1. 当前部署的全省底图 `gis_dem_henan` 通常是 **EPSG:32650**，飞行产出的 `dtm.tif` 通常是 **EPSG:4326**，实际值以栅格元数据查询结果为准
2. 更新前必须先把 DTM 投影重采样到 `gis_dem_henan` 的实际 SRID，不能写死 SRID
3. 用 `ST_MapAlgebra` 表达式把目标范围内的有效像元覆盖成新 DTM 的值，并保留新 DTM NoData 对应的原值
4. 一个事务里完成备份、覆盖、统计信息刷新和抽样校验。校验失败时回滚事务

## 10.5 风险与注意事项

1. 覆盖会改变所有读取 `gis_dem_henan` 的业务结果。必须保留备份表，确认验收通过后再删除。
2. DTM 通常为厘米级，`gis_dem_henan` 可能为米级。覆盖时按目标栅格分辨率重采样，结果不等同于保留原始 DTM 分辨率。
3. 项目范围边缘可能出现高程跳变。需要缓冲时使用米制 `p_buffer_m`，并在覆盖前检查缓冲范围是否误伤相邻项目。
4. `gis_ground_z()` 在项目区内优先读取精细 DTM。物理覆盖不会改变该函数的项目区结果。
5. 大范围切片更新会产生较大 IO。建议先在副本库用同样的 PostGIS 版本执行并记录耗时。
