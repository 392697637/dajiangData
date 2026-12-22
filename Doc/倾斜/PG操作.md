# PG 操作文件：倾斜摄影障碍网格和路径数据

本文件负责把 WebODM 产出的 DSM、DTM 和模型元数据写入现有 PostgreSQL/PostGIS 库，生成三维障碍网格并刷新路径规划数据。文中的 SQL 面向现有 `public` schema 和 `gis_grid_nodes_<project_id>` 项目网格表。

**核心原则**：不另起 `uav` schema，不新建整套成果归档表，只在现有体系里新增项目和期次两个维度。所有生产操作先写 staging，验收通过后再切换 active。

## 目录

- [0. 快速执行清单](#0-快速执行清单)
- [1. 最终目的和实现效果](#1-最终目的和实现效果)
- [2. 前置数据](#2-前置数据)
- [3. 与当前工程的对应关系](#3-与当前工程的对应关系)
  - [3.1 `block_mask` 和 `is_flyable` 的约定](#31-block_mask-和-is_flyable-的约定)
- [4. 库和扩展（复用现有）](#4-库和扩展复用现有)
- [5. 双表命名规则](#5-双表命名规则)
- [6. DSM / DTM 导入](#6-dsm--dtm-导入)
  - [6.1 raster2pgsql 导入 staging](#61-raster2pgsql-导入-staging)
  - [6.2 项目配置登记与双表切换](#62-项目配置登记与双表切换)
- [7. 高程采样：统一选源函数](#7-高程采样统一选源函数)
  - [7.1 高程数据源的选择规则](#71-高程数据源的选择规则)
  - [7.2 新增统一选源函数 gis_ground_z()](#72-新增统一选源函数-gis_ground_z)
  - [7.3 建筑相对高度](#73-建筑相对高度)
  - [7.4 速查：什么时候用哪个源](#74-速查什么时候用哪个源)
- [8. 网格生成：复用 gis_grid_nodes_<project_id>](#8-网格生成复用-gis_grid_nodes_project_id)
  - [8.1 给 Cesium 的网格接口](#81-给-cesium-的网格接口)
- [9. 自动入库与展示流程](#9-自动入库与展示流程)
  - [9.1 一次自动入库的标准动作](#91-一次自动入库的标准动作)
  - [9.2 回滚](#92-回滚)
  - [9.3 首次飞 / 重飞 两种场景](#93-首次飞--重飞-两种场景)
- [10. PG 验收顺序](#10-pg-验收顺序)
  - [10.1 数据库和 active 配置检查](#101-数据库和-active-配置检查)
  - [10.2 高程和阻塞位检查](#102-高程和阻塞位检查)
  - [10.3 接口和前端检查](#103-接口和前端检查)
- [11. 更新全省/全区粗底图 gis_dem_henan 的方案](#11-更新全省全区粗底图-gis_dem_henan-的方案)
  - [11.1 与叠加查询方案的取舍](#111-与叠加查询方案的取舍)
  - [11.2 更新思路](#112-更新思路)
  - [11.3 统一更新函数 gis_dem_patch_update()](#113-统一更新函数-gis_dem_patch_update)
  - [11.4 调用方式](#114-调用方式)
  - [11.5 回滚](#115-回滚)
  - [11.6 风险与注意事项](#116-风险与注意事项)

## 0. 快速执行清单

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
4. 在数据库事务中执行 `gis_tilt_swap(<PROJECT_ID>, <YYYYMM>)` 和 `gis_mark_dsm_obstacle(<PROJECT_ID>)`。任一返回码不是 200 时回滚。
5. 在同一事务中重新执行电子围栏、建筑和其他需要刷新范围的打标函数，然后提交事务。
6. 调用现有 A* 路径函数。路径规划失败时不发送成功事件。
7. 用第 10 节的验收 SQL 检查项目区内、项目区外和 NoData 点位，再刷新后端网格接口和 Cesium 图层。

切换和打标应放在同一个数据库事务中。导入失败或验收不通过时只删除 staging，active 表和线上路径保持原状。

### 0.1 操作约定

- 项目编码只使用小写英文字母、数字和下划线，建议长度不超过 40 个字符。项目编码会进入表名和动态 SQL。
- 栅格和网格平面坐标统一使用 EPSG:4326，高程单位统一为米。`gis_dem_henan` 的存储 SRID 以实际栅格元数据为准，当前部署通常为 EPSG:32650。
- `gis_dem_elevation_base()` 返回带 Z 值的 geometry。需要数值高程时必须使用 `ST_Z(...)`，不能直接把函数结果赋给 `double precision`。
- 数据库密码不写入文档、脚本或命令历史。交互执行可以让 `psql` 提示输入密码，自动化执行使用仅当前任务可读的 `PGPASSFILE`。
- 所有批处理命令都应带 `-v ON_ERROR_STOP=1`。任一步失败都要停止，不继续切换 active。

## 1. 最终目的和实现效果

**最终目的**：把 WebODM 产出的倾斜摄影 DSM 变成可用的三维障碍数据，直接喂给现有路径规划函数，让无人机在真实地形和建筑之上自动算出一条既能飞、又不会撞的航线。

**实现效果**：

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
   - 效果：流程见第 9 节（WebODM → staging → active → 重打标 → 前端刷新）

**最终交付物**：一张可直接给 Cesium 渲染的三维障碍网格 + 一条避开所有障碍的飞行航线 JSON。

## 2. 前置数据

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

**全局约定**：所有 Raster、网格、路径和 Cesium 统一使用 EPSG:4326 坐标系、海拔（椭球高）垂直基准；点云核验与质量报告留档见 [WebODM操作.md](./WebODM操作.md)。

建议为每一期成果保存一个入库清单，至少包含项目编码、实际期次、WebODM task ID、DSM/DTM 文件路径、文件 SHA-256、源文件 SRID、垂直基准、质量报告路径和入库操作者。双表模式回滚依赖这份清单中的上一期原始文件。

3D Tiles 文件只由前后端使用，发布方式见 [前后端操作.md](./前后端操作.md) 第 3 节。PG 计算的核心输入是 `dsm.tif`，点云和报告用于检查与追溯。

## 3. 与当前工程的对应关系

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
   - 说明：全省（或全省/全区范围）DTM/地面高程栅格（**EPSG:32650**，与 11.2 节投影回写保持一致）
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

1. **`public.gis_tilt_product` 表**：登记项目的 active DSM/DTM 表名、footprint、期次（每项目一行）
2. **每项目 4 张栅格表**：`gis_dsm_/gis_dtm_<proj>_active/staging`（DSM + DTM 各一张 active、一张 staging）
3. **`gis_ground_z(geom)`**：统一地面高程选源，项目区内走精细 DTM、区外兜底全省 DEM
4. **`gis_mark_dsm_obstacle(...)`**：按项目当前生效 DSM 写倾斜摄影位 `block_mask & 8`
5. **`gis_building_height_report(...)`**：按项目输出建筑标称高度与 DSM 校准真实高度（见 7.3.1）
6. **`gis_dem_patch_update(...)`**：可选，把项目 DTM 物理回写全省 gis_dem_henan（见第 11 节）

### 3.1 `block_mask` 和 `is_flyable` 的约定

现有网格使用位掩码记录阻塞来源。倾斜摄影 DSM 使用 bit 8，避免和已有地形 bit 4 冲突。

| 位值 | 含义 | 本文是否写入 |
| ---: | --- | --- |
| `1` | 公共电子围栏 | 由现有电子围栏函数写入 |
| `2` | 建筑物 | 由 `gis_mark_buildings` 写入 |
| `4` | 地形或地物障碍 | 由现有地形模块写入 |
| `8` | 倾斜摄影 DSM 障碍 | 由本文 `gis_mark_dsm_obstacle` 写入 |
| `16` | DEM 障碍 | 由现有 DEM 模块写入 |
| `32` | 项目专属电子围栏 | 由现有电子围栏函数写入 |

`block_mask` 记录来源，`is_flyable` 才是 A* 函数使用的综合可飞状态。设置或清除 bit 8 时必须同步维护 `is_flyable`，否则页面上可能有红色障碍而路径仍穿过障碍。建筑和电子围栏函数已经包含这项同步逻辑，DSM 函数也按相同规则执行。

相关现有函数的源码入口如下。

- 网格生成见 [3.1粗三维网格生成.sql](../../PGSQL/函数/2电子围栏/3.1粗三维网格生成.sql)
- 电子围栏打标见 [3.2电子围栏打标记.sql](../../PGSQL/函数/2电子围栏/3.2电子围栏打标记.sql)
- 建筑打标见 [4.2建筑标记.sql](../../PGSQL/函数/4建筑/4.2建筑标记.sql)
- DEM 高程入口见 [6.1DEM.sql](../../PGSQL/函数/6DEM/6.1DEM.sql)

## 4. 库和扩展（复用现有）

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
3. **默认 SRID**
   - 项：默认 SRID
   - 项目 footprint、网格和接口平面坐标：**EPSG:4326**
   - `public.gis_dem_henan`：以栅格元数据为准，当前部署通常为 **EPSG:32650**
4. **垂直基准**
   - 项：垂直基准
   - 现有值：必须在项目字典里注明（正高 / 相对高 / 椭球高）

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

## 5. 双表命名规则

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

~~~sql
-- 倾斜项目配置：每项目一行，记录 active 表和元数据，staging 表名按规则推导
CREATE TABLE IF NOT EXISTS public.gis_tilt_product (
  id bigserial PRIMARY KEY,
  project_id text NOT NULL,                    -- 32位hex串，与 gis_grid_nodes_/gis_buildings_ 表名后缀一致，全项目唯一
  block_code text NOT NULL DEFAULT 'default',  -- 每项目一行，占位用，不进表名
  footprint geometry(Polygon, 4326) NOT NULL,
  active_period text NOT NULL,              -- 当前 active 表对应的期次，例如 '202612'
  active_table  text NOT NULL,             -- 当前生效 DSM 表名，例如 'public.gis_dsm_<project_id>_active'
  dtm_active_table text,                  -- 当前生效 DTM 表名，例如 'public.gis_dtm_<project_id>_active'
  webodm_task_id text,                     -- 本次切换对应的 WebODM 任务 ID（可空），用于反查具体飞行任务与精度报告
  updated_at timestamptz NOT NULL DEFAULT now(),
  CHECK (project_id ~ '^[0-9a-fA-F]{32}$'),
  CHECK (active_period ~ '^[0-9]{6}$'),
  CHECK (ST_SRID(footprint) = 4326),
  CHECK (ST_IsValid(footprint)),
  UNIQUE (project_id, block_code)
);
CREATE INDEX IF NOT EXISTS idx_gis_tilt_product_geom ON public.gis_tilt_product USING gist (footprint);

-- 表和字段注释
COMMENT ON TABLE public.gis_tilt_product IS '倾斜成果登记表：每项目一行，记录本期 DSM/DTM 栅格表名、期次和 footprint';
COMMENT ON COLUMN public.gis_tilt_product.id IS '主键';
COMMENT ON COLUMN public.gis_tilt_product.project_id IS '项目ID（32位hex），与 gis_grid_nodes_/gis_buildings_ 表名后缀一致';
COMMENT ON COLUMN public.gis_tilt_product.block_code IS '占位字段，每项目固定 default，不进表名';
COMMENT ON COLUMN public.gis_tilt_product.footprint IS '项目区外廓范围，EPSG:4326';
COMMENT ON COLUMN public.gis_tilt_product.active_period IS '当前 active 表对应的期次，格式 YYYYMM';
COMMENT ON COLUMN public.gis_tilt_product.active_table IS '当前生效 DSM 栅格表全名，如 public.gis_dsm_<project_id>_active';
COMMENT ON COLUMN public.gis_tilt_product.dtm_active_table IS '当前生效 DTM 栅格表全名；为空表示没入过 DTM，走全省 gis_dem_henan 兜底';
COMMENT ON COLUMN public.gis_tilt_product.webodm_task_id IS '本次切换对应的 WebODM 任务 ID（可空），用于反查具体飞行任务、照片数量和精度报告';
COMMENT ON COLUMN public.gis_tilt_product.updated_at IS '最近一次切换时间';
~~~

## 6. DSM / DTM 导入

### 6.1 raster2pgsql 导入 staging

以下命令直接复制粘贴执行（cmd 窗口），所有库名、表名、路径已写死。

**全流程速查卡（从原始 tif 到 active 可用，按编号顺序执行）**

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
第 8 步：gis_tilt_swap 切换成 active              (psql)
   │
   ▼
第 9 步：gis_mark_dsm_obstacle 打障碍             (psql)
   │
   ▼
   active 表 + 网格 block_mask 已更新，A* 可直接跑
```

**第 1 步：连接数据库并清理残留 staging** (cmd)

~~~cmd
set PGPASSWORD=KtdpostSQL@2026!@#
psql -h 192.168.110.6 -p 5432 -U zhuoyi -d ktd_lx_test -c "DROP TABLE IF EXISTS public.gis_dsm_2c95908e958f3b75019593551f520126_staging; DROP TABLE IF EXISTS public.gis_dtm_2c95908e958f3b75019593551f520126_staging;"
~~~

**第 2 步：gdalwarp 把 UTM tif 重投影成 4326** (cmd)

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

**第 3 步：raster2pgsql 生成 .sql** (cmd)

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

**第 4 步：导入 staging** (cmd)

~~~cmd
set PGPASSWORD=KtdpostSQL@2026!@#

psql -h 192.168.110.6 -p 5432 -U zhuoyi -d ktd_lx_test -f "D:\DJDATA\out\Task-of-2026-09-15T083826897Z-all\odm_dem\gis_dsm_2c95908e958f3b75019593551f520126_staging.sql"

psql -h 192.168.110.6 -p 5432 -U zhuoyi -d ktd_lx_test -f "D:\DJDATA\out\Task-of-2026-09-15T083826897Z-all\odm_dem\gis_dtm_2c95908e958f3b75019593551f520126_staging.sql"
~~~

**第 5 步：判断坐标是否误标** (psql)

~~~sql
SELECT MIN(ST_XMin(ST_ConvexHull(rast))) AS min_x,
       MIN(ST_YMin(ST_ConvexHull(rast))) AS min_y
FROM public.gis_dsm_2c95908e958f3b75019593551f520126_staging;
~~~

- `min_x/min_y` 是 `113.x/34.x` 小数 → 直接跳第 7 步
- 仍是 `72万/385万` 大数 → 跑第 6 步兜底

**第 6 步：兜底修复 gis_dem_fix_srid（通常不会跑到）** (psql)

首次使用先建函数（只建一次，之后每次切项目直接调用）：

~~~sql
SELECT gis_drop_function('gis_dem_fix_srid');

-- =============================================================================
-- 函数介绍：gis_dem_fix_srid
-- 主要作用：修复 raster2pgsql 误标 SRID 的 staging 栅格。先判断坐标是否已是 4326（是则跳过转换），
--          否则用全省底图反推 UTM zone，删 CHECK 约束后 ST_Transform 重投影成 4326。
-- 入参说明：p_project_id 为项目ID（32位hex），用于拼出 gis_dsm_<id>_staging / gis_dtm_<id>_staging 表名。
-- 返回说明：返回 code=200 成功（含"无需转换"）；400 参数或前置条件错；500 内部错。
-- 注意事项：依赖 staging 表已导入完成（第 3 步）；UTM 东/北坐标自身无法判断 zone（43~53 都能转出合法经纬度，
--          round-trip 正反变换又是恒等），所以改为用 public.gis_dem_henan 的覆盖范围反推：
--          只有正确 zone 转出来的点才落进底图范围；
--          删约束是因为 ST_Transform 后瓦片宽度/高度/范围/对齐都会变，原 CHECK 约束会阻止 UPDATE。
-- =============================================================================
CREATE OR REPLACE FUNCTION public.gis_dem_fix_srid(
    p_project_id VARCHAR
)
RETURNS TABLE (code integer, table_name text, msg text, count bigint)
LANGUAGE plpgsql
AS $$
DECLARE
    v_start_time timestamptz := clock_timestamp();
    v_dsm_staging TEXT;
    v_dtm_staging TEXT;
    v_rec record;
    v_rows_dsm BIGINT := 0;
    v_rows_dtm BIGINT := 0;
    v_src_srid INTEGER;
    v_ulx DOUBLE PRECISION;
    v_uly DOUBLE PRECISION;
    v_z INTEGER;
    v_hit BOOLEAN;
    v_dem_srid INTEGER;
    v_log_sql text;
BEGIN
    v_log_sql := format('SELECT * FROM public.gis_dem_fix_srid(%L);', p_project_id);

    IF p_project_id IS NULL OR btrim(p_project_id) = '' THEN
        code := 400;
        table_name := NULL;
        msg := format('参数错误：项目ID不能为空，执行时间 %s 秒', ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    v_dsm_staging := 'gis_dsm_' || regexp_replace(p_project_id, '[^0-9a-zA-Z_]', '', 'g') || '_staging';
    v_dtm_staging := 'gis_dtm_' || regexp_replace(p_project_id, '[^0-9a-zA-Z_]', '', 'g') || '_staging';
    table_name := v_dsm_staging;

    IF to_regclass(format('%I.%I', current_schema(), v_dsm_staging)) IS NULL THEN
        code := 400;
        msg := format('参数错误：DSM staging 表不存在：%s，请先跑第 3 步导入，执行时间 %s 秒', v_dsm_staging, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    -- 前置：全省底图用于反推 zone，先确认存在并取其 SRID，后续把候选点转到底图坐标系做覆盖判断
    IF to_regclass('public.gis_dem_henan') IS NULL THEN
        code := 400;
        msg := format('参数错误：全省底图 public.gis_dem_henan 不存在，无法判断 UTM zone，执行时间 %s 秒',
                       ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;
    SELECT ST_SRID(rast) INTO v_dem_srid FROM public.gis_dem_henan LIMIT 1;

    -- 0. 先判断坐标是否已是 4326（小数坐标落在中国范围）：是则跳过转换，1 秒返回
    EXECUTE format('SELECT ST_UpperLeftX(rast), ST_UpperLeftY(rast) FROM %I.%I LIMIT 1',
                   current_schema(), v_dsm_staging) INTO v_ulx, v_uly;

    IF v_ulx BETWEEN 73 AND 135 AND v_uly BETWEEN 18 AND 54 THEN
        -- 已是经纬度还要落在底图范围内：不在说明之前按错误 zone 转过，不能当成正常跳过
        SELECT EXISTS (
            SELECT 1 FROM public.gis_dem_henan
            WHERE rast && ST_Transform(ST_SetSRID(ST_MakePoint(v_ulx, v_uly), 4326), v_dem_srid)
        ) INTO v_hit;
        IF NOT v_hit THEN
            code := 400;
            msg := format('坐标已是 4326 但不在全省底图范围（X=%s, Y=%s），疑似之前按错误 zone 转过，库内无法二次纠正：请删表重导，执行时间 %s 秒',
                          round(v_ulx::numeric, 6), round(v_uly::numeric, 6),
                          ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
            count := 0;
            INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
            RETURN NEXT;
            RETURN;
        END IF;
        code := 200;
        msg := format('坐标已是 4326（X=%s, Y=%s），无需转换，执行时间 %s 秒',
                      round(v_ulx::numeric, 6), round(v_uly::numeric, 6),
                      ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        RETURN NEXT;
        RETURN;
    END IF;

    -- 1. 坐标是 UTM 米制：逐个候选 zone 转成经纬度，只有正确 zone 转出来的点能落进全省底图范围
    --    UTM 东/北坐标自身无法判断 zone，round-trip 正反变换对任何 zone 都是恒等，旧写法必然取第一个 43
    FOREACH v_z IN ARRAY ARRAY[43,44,45,46,47,48,49,50,51,52,53] LOOP
        SELECT EXISTS (
            SELECT 1 FROM public.gis_dem_henan
            WHERE rast && ST_Transform(ST_SetSRID(ST_MakePoint(v_ulx, v_uly), 32600 + v_z), v_dem_srid)
        ) INTO v_hit;
        IF v_hit THEN
            v_src_srid := 32600 + v_z;
            EXIT;
        END IF;
    END LOOP;

    IF v_src_srid IS NULL THEN
        code := 400;
        msg := format('自动判断 UTM zone 失败：瓦片坐标按 43~53 任一 zone 转换都不在全省底图范围内，请检查源 tif 坐标系或 gis_dem_henan 覆盖范围，执行时间 %s 秒',
                       ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    -- 2. 删 DSM staging 所有 CHECK 约束（ST_Transform 后宽度/高度/范围/对齐都会变）
    FOR v_rec IN
        SELECT conname FROM pg_constraint
        WHERE conrelid = format('%I.%I', current_schema(), v_dsm_staging)::regclass AND contype = 'c'
    LOOP
        EXECUTE format('ALTER TABLE %I.%I DROP CONSTRAINT %I;', current_schema(), v_dsm_staging, v_rec.conname);
    END LOOP;

    -- 3. 删 DTM staging 所有 CHECK 约束（如果表存在）
    IF to_regclass(format('%I.%I', current_schema(), v_dtm_staging)) IS NOT NULL THEN
        FOR v_rec IN
            SELECT conname FROM pg_constraint
            WHERE conrelid = format('%I.%I', current_schema(), v_dtm_staging)::regclass AND contype = 'c'
        LOOP
            EXECUTE format('ALTER TABLE %I.%I DROP CONSTRAINT %I;', current_schema(), v_dtm_staging, v_rec.conname);
        END LOOP;
    END IF;

    -- 4. DSM：真实 SRID 标签 + 重投影成 4326
    EXECUTE format('UPDATE %I.%I SET rast = ST_Transform(ST_SetSRID(rast, %s), 4326);', current_schema(), v_dsm_staging, v_src_srid);
    GET DIAGNOSTICS v_rows_dsm = ROW_COUNT;

    -- 5. DTM：同上（如果表存在）
    IF to_regclass(format('%I.%I', current_schema(), v_dtm_staging)) IS NOT NULL THEN
        EXECUTE format('UPDATE %I.%I SET rast = ST_Transform(ST_SetSRID(rast, %s), 4326);', current_schema(), v_dtm_staging, v_src_srid);
        GET DIAGNOSTICS v_rows_dtm = ROW_COUNT;
    END IF;

    -- 6. 注意：VACUUM 不能在事务块内执行，函数返回后由调用方在 psql 里手动跑

    code := 200;
    msg := format('自动判断 zone=%s（EPSG:%s）；DSM 重投影 %s 片；DTM 重投影 %s 片；耗时 %s 秒',
                  v_src_srid - 32600, v_src_srid, v_rows_dsm, v_rows_dtm,
                  ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
    count := v_rows_dsm + v_rows_dtm;
    RETURN NEXT;

EXCEPTION WHEN OTHERS THEN
    code := 500;
    table_name := v_dsm_staging;
    msg := format('ERR %s: %s，执行时间 %s 秒', SQLSTATE, SQLERRM, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
    count := 0;
    INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
    RETURN NEXT;
END $$;
~~~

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

**第 7 步：补表注释 + 抽样验证** (psql)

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

**第 8 步：切换成 active** (psql)

~~~sql
SELECT * FROM public.gis_tilt_swap(
  '2c95908e958f3b75019593551f520126',
  '202609',
  'task-2026-09-15T083826897Z'
);
~~~

**第 9 步：给网格打 DSM 障碍位** (psql)

~~~sql
SELECT * FROM public.gis_mark_dsm_obstacle('2c95908e958f3b75019593551f520126', 15);
~~~

第 9 步要求 `gis_grid_nodes_<project_id>` 已存在，该表由现有函数 `gis_generate_3d_grid` 生成，函数定义在 `PGSQL/函数/2电子围栏/3.1粗三维网格生成.sql`（本库尚未部署，先整体执行该文件创建函数）。函数建好后按项目 footprint 生成网格（高程 90~140 米、间距 50 米），再跑上面的打标：

~~~sql
SELECT * FROM public.gis_generate_3d_grid(
  '2c95908e958f3b75019593551f520126',
  '{"type":"Polygon","coordinates":[[[113.467644946,34.810705092],[113.467644946,34.821653029],[113.482335711,34.821653029],[113.482335711,34.810705092],[113.467644946,34.810705092]]]}',
  90, 140, 50);
~~~

---

**预检：导入后检查栅格坐标是否误标**

WebODM 输出的 dsm.tif/dtm.tif 通常是 UTM 米制（如 EPSG:32638），`raster2pgsql -s 4326` 只是把标签标成 4326、坐标值没换算，导入后表现为 `ST_UpperLeftX` 是几十万的大数（正常应是 113.x 这类小数）。本机没有 GDAL 命令行，直接在库里判断和修复（见上面 ④⑤）。

**补充：抽样点验证（可调）**

抽样点验证 DSM 和 DTM 的高程范围。`ST_Value()` 返回 `NULL` 表示 NoData 或没有命中栅格，不能把它当成 0 米。

~~~sql
WITH sample AS (
  SELECT ST_SetSRID(ST_Point(<lon>, <lat>), 4326) AS geom
)
SELECT ST_Z(public.gis_dem_elevation_base(s.geom, 'public.gis_dsm_2c95908e958f3b75019593551f520126_staging')) AS dsm_z,
       ST_Z(public.gis_dem_elevation_base(s.geom, 'public.gis_dtm_2c95908e958f3b75019593551f520126_staging')) AS dtm_z
FROM sample AS s;
~~~

必须确认 SRID、像元大小、NoData、范围和抽样高程。坐标误标时按上面 ⑤ 在库内 `ST_Transform` 重投影，不要只改 SRID 标签。验证不通过时删除 staging，active 表不做修改。

### 6.2 项目配置登记与双表切换

staging 表验证通过后，调用一次 `gis_tilt_swap(project_id, active_period)` 完成切换。省略期次时可以使用兼容的一参数入口。**DSM 永远切换；DTM 是否切换由函数自动探测 staging 表是否存在**——没生成 dtm staging 时旧 active 保持不动，避免把还有效的 DTM 表 DROP 掉。

**函数定义（建一次，永久复用）**：

~~~sql
SELECT gis_drop_function('gis_tilt_swap');

-- =============================================================================
-- 函数介绍：gis_tilt_swap
-- 主要作用：把项目 staging 栅格切换成 active，并自动登记 gis_tilt_product 项目配置。
-- 入参说明：p_project_id 为项目ID（32位hex），用于拼栅格表名和定位 gis_tilt_product；
--          p_active_period 为成果期次 YYYYMM，省略时使用当前月份；
--          p_webodm_task_id 为本次飞行对应的 WebODM 任务 ID（可空），用于反查任务与精度报告。
-- 返回说明：返回 code / table_name / msg / count，供自动化入库判断成功与失败。
-- 注意事项：DSM 永远切换；DTM 仅当 staging 存在时切换；footprint 自动从 DSM active 栅格取 extent。
-- =============================================================================
CREATE OR REPLACE FUNCTION gis_tilt_swap(
    p_project_id VARCHAR,
    p_active_period VARCHAR DEFAULT NULL,
    p_webodm_task_id VARCHAR DEFAULT NULL
)
RETURNS TABLE (code integer, table_name text, msg text, count bigint)
LANGUAGE plpgsql
AS $$
DECLARE
    v_start_time timestamptz := clock_timestamp();
    v_project_id TEXT;
    v_dsm_active TEXT;
    v_dsm_staging TEXT;
    v_dtm_active TEXT;
    v_dtm_staging TEXT;
    v_dtm_existed BOOLEAN;
    v_footprint GEOMETRY;
    v_active_period TEXT;
    v_dsm_count BIGINT;
    v_dsm_srid_min INTEGER;
    v_dsm_srid_max INTEGER;
    v_dtm_count BIGINT;
    v_dtm_srid_min INTEGER;
    v_dtm_srid_max INTEGER;
    v_log_sql text;
BEGIN
    v_log_sql := format('SELECT * FROM public.gis_tilt_swap(%L, %L, %L);',
        p_project_id, COALESCE(p_active_period, 'NULL'), COALESCE(p_webodm_task_id, 'NULL'));

    v_project_id := regexp_replace(btrim(p_project_id), '[^0-9a-fA-F]', '', 'g');
    IF v_project_id IS NULL OR v_project_id !~ '^[0-9a-fA-F]{32}$' THEN
        code := 400;
        table_name := NULL;
        msg := format('参数错误：project_id 必须是 32 位十六进制串，执行时间 %s 秒', ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    v_active_period := COALESCE(NULLIF(btrim(p_active_period), ''), to_char(clock_timestamp(), 'YYYYMM'));
    IF v_active_period !~ '^[0-9]{6}$' THEN
        code := 400;
        table_name := NULL;
        msg := format('参数错误：active_period 必须是 YYYYMM 格式，执行时间 %s 秒', ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    v_dsm_active  := 'gis_dsm_' || v_project_id || '_active';
    v_dsm_staging := 'gis_dsm_' || v_project_id || '_staging';
    v_dtm_active  := 'gis_dtm_' || v_project_id || '_active';
    v_dtm_staging := 'gis_dtm_' || v_project_id || '_staging';
    table_name := v_dsm_active;

    -- 同一项目不能并发切换，锁只在当前事务内有效
    PERFORM pg_advisory_xact_lock(hashtextextended('gis_tilt_swap:' || v_project_id, 0));

    -- DSM staging 必须存在
    IF to_regclass(format('%I.%I', current_schema(), v_dsm_staging)) IS NULL THEN
        code := 404;
        msg := format('DSM staging 不存在：%s.%s，执行时间 %s 秒', current_schema(), v_dsm_staging, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    -- DSM staging 元数据校验：切片数 > 0 且 SRID = 4326
    EXECUTE format('SELECT COUNT(*), MIN(ST_SRID(rast)), MAX(ST_SRID(rast)) FROM %I.%I',
        current_schema(), v_dsm_staging)
    INTO v_dsm_count, v_dsm_srid_min, v_dsm_srid_max;
    IF v_dsm_count = 0 OR v_dsm_srid_min IS DISTINCT FROM 4326 OR v_dsm_srid_max IS DISTINCT FROM 4326 THEN
        code := 422;
        msg := format('DSM staging 元数据不合格：tile_count=%s，srid=%s-%s，要求 tile_count>0 且 SRID=4326，执行时间 %s 秒',
            v_dsm_count, v_dsm_srid_min, v_dsm_srid_max, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    -- 探测 DTM staging 是否存在（不报错）
    v_dtm_existed := to_regclass(format('%I.%I', current_schema(), v_dtm_staging)) IS NOT NULL;
    IF v_dtm_existed THEN
        EXECUTE format('SELECT COUNT(*), MIN(ST_SRID(rast)), MAX(ST_SRID(rast)) FROM %I.%I',
            current_schema(), v_dtm_staging)
        INTO v_dtm_count, v_dtm_srid_min, v_dtm_srid_max;
        IF v_dtm_count = 0 OR v_dtm_srid_min IS DISTINCT FROM 4326 OR v_dtm_srid_max IS DISTINCT FROM 4326 THEN
            code := 422;
            msg := format('DTM staging 元数据不合格：tile_count=%s，srid=%s-%s，要求 tile_count>0 且 SRID=4326，执行时间 %s 秒',
                v_dtm_count, v_dtm_srid_min, v_dtm_srid_max, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
            count := 0;
            INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
            RETURN NEXT;
            RETURN;
        END IF;
    END IF;

    -- 1. DSM 切换（RENAME TO 后面只能写表名，不能带 schema 前缀）
    EXECUTE format('DROP TABLE IF EXISTS %I.%I', current_schema(), v_dsm_active);
    EXECUTE format('ALTER TABLE %I.%I RENAME TO %I', current_schema(), v_dsm_staging, v_dsm_active);

    -- 2. DTM 仅当 staging 存在时切换
    IF v_dtm_existed THEN
        EXECUTE format('DROP TABLE IF EXISTS %I.%I', current_schema(), v_dtm_active);
        EXECUTE format('ALTER TABLE %I.%I RENAME TO %I', current_schema(), v_dtm_staging, v_dtm_active);
    END IF;

    -- 3. 从新 active DSM 自动取 footprint（ST_MetaData 逐瓦片聚合，避免依赖 ST_Extent(raster)）
    EXECUTE format($sql$
        SELECT ST_MakeEnvelope(
          MIN((md).upperleftx),
          MIN((md).upperlefty + (md).height * (md).scaley),
          MAX((md).upperleftx + (md).width * (md).scalex),
          MAX((md).upperlefty),
          4326
        )
        FROM (SELECT ST_MetaData(rast) AS md FROM %I.%I) t
    $sql$, current_schema(), v_dsm_active)
    INTO v_footprint;
    IF v_footprint IS NULL OR ST_IsEmpty(v_footprint) OR NOT ST_IsValid(v_footprint) THEN
        code := 500;
        msg := format('DSM active 栅格范围为空或无效：%s.%s，执行时间 %s 秒', current_schema(), v_dsm_active, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    -- 4. 登记 / 更新 gis_tilt_product（DTM 没切时 dtm_active_table 保留原值）
    INSERT INTO public.gis_tilt_product(project_id, block_code, footprint, active_period, active_table, dtm_active_table, webodm_task_id)
    VALUES (
        v_project_id, 'default', v_footprint,
        v_active_period,
        current_schema() || '.' || v_dsm_active,
        CASE WHEN v_dtm_existed THEN current_schema() || '.' || v_dtm_active ELSE NULL END,
        NULLIF(btrim(p_webodm_task_id), '')
    )
    ON CONFLICT (project_id, block_code) DO UPDATE
        SET active_period    = EXCLUDED.active_period,
            active_table     = EXCLUDED.active_table,
            dtm_active_table = CASE WHEN v_dtm_existed
                                    THEN EXCLUDED.dtm_active_table
                                    ELSE public.gis_tilt_product.dtm_active_table END,
            footprint        = EXCLUDED.footprint,
            webodm_task_id   = EXCLUDED.webodm_task_id,
            updated_at       = now();

    code := 200;
    count := v_dsm_count;
    msg := format('project=%s DSM 已切为 %s.%s；DTM %s；footprint 已自动取自栅格，执行时间 %s 秒',
        v_project_id, current_schema(), v_dsm_active,
        CASE WHEN v_dtm_existed THEN '已切为 ' || current_schema() || '.' || v_dtm_active ELSE '未动（无 staging）' END,
        ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
    RETURN NEXT;
END;
$$;

COMMENT ON FUNCTION gis_tilt_swap(VARCHAR, VARCHAR, VARCHAR, VARCHAR, VARCHAR, VARCHAR) IS
  '把项目 staging 切换成 active 并自动登记 gis_tilt_product；DTM 按 staging 是否存在自动切换；webodm_task_id / 正射 / 点云 / 3D Tiles 路径引用一并登记';
~~~

**每次切换只需一行**：

~~~sql
SELECT * FROM public.gis_tilt_swap(
  '2c95908e958f3b75019593551f520126',
  '202609',
  'task-2026-09-15T083826897Z'
);
-- 返回示例： code=200  msg="project=2c95908e958f3b75019593551f520126 DSM 已切为 public.gis_dsm_2c95908e958f3b75019593551f520126_active；DTM 未动（无 staging）；footprint 已自动取自栅格"
~~~

生产更新时将切换和打标放入同一事务。客户端收到非 200 返回码后执行 `ROLLBACK`，不要继续调用路径规划。

~~~sql
BEGIN;
SELECT * FROM public.gis_tilt_swap('2c95908e958f3b75019593551f520126', '202609');
SELECT * FROM public.gis_mark_dsm_obstacle('2c95908e958f3b75019593551f520126', 15);
-- 继续执行电子围栏和建筑打标，确认各函数返回 200 后提交
COMMIT;
~~~

回滚方式：见 9.2。

## 7. 高程采样：统一选源函数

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

### 7.1 高程数据源的选择规则

**高度基准：全系统统一海拔（椭球高），不存在"离地高度"**

1. **项目区内**：用精细 DTM（`gis_dtm_<project>_active`），厘米级精度
2. **项目区外 或 区内 DTM 是 NoData**：兜底走全省粗 DEM（`public.gis_dem_henan`），米级精度
3. **不物理覆盖 `gis_dem_henan`**：全省底图保持不变，项目区的精细高程独立存表

**海拔基准对齐说明（网格点 / DSM / DTM / 地面Z 全部同基准）**：

1. **网格点 `n.alt`**
   - 来源：`gis_generate_3d_grid` 从传入 GeoJSON 面外包框的 `(最小经度, 最小纬度)` 起，高度方向从 0 米（海平面）按 `p_resolution` 步长向上叠
   - 含义：网格点的**绝对海拔**，z=0 就是海平面，不是"离地高度"
2. **DSM 像元 `dsm_z`**
   - 来源：WebODM 输出的 `dsm.tif`
   - 含义：该处屋顶/树冠/地物的**绝对海拔**
3. **DTM 像元 / `gis_ground_z`**
   - 来源：WebODM 输出的 `dtm.tif` 或全省 `gis_dem_henan`
   - 含义：该处裸地面的**绝对海拔**

**障碍判定为什么能直接比**：

```
n.alt（网格点海拔） <= dsm_z（屋顶海拔） + clearance（净空）
```

左右两边都是海拔，直接比较就是净距离，不需要再减地面高。举例（丘陵区，地面海拔 80 米，20 米建筑，屋顶海拔 100 米，clearance 15 米）：

- 网格点 alt=90（海拔 90 米，物理上在建筑内部）
- dsm_z=100（屋顶海拔）
- 判断：`90 <= 100 + 15 = 115` → 命中，标障碍

**为什么必须是海拔，不能用"离地高度"**：

1. 多片飞行区地面海拔不同（A 区地面 50 米，B 区地面 500 米），网格用"离地高度"时 z=100 在 A 区是海拔 150，在 B 区是海拔 600，跨区 A* 航线会撞地/撞山
2. DSM/DTM 栅格本身就是海拔栅格，拿来直接跟网格 `alt` 比，一次换算都不用做
3. 现有 `gis_dem_elevation_base` / `gis_ground_z` 也都是海拔，整条链路同基准

### 7.2 新增统一选源函数 `gis_ground_z()`

调用方永远只调这一个函数，不用关心"这个点在不在项目区内"：

~~~sql
SELECT gis_drop_function('gis_ground_z');

-- =============================================================================
-- 函数介绍：gis_ground_z
-- 主要作用：统一地面高程入口；点在项目区内走精细 DTM，区外/NoData 兜底走全省 gis_dem_henan。
-- 入参说明：p_geom 采样点几何（EPSG:4326），其他 SRID 自动转换。
-- 返回说明：返回地面高程 double precision；输入为 NULL 时返回 NULL。
-- 注意事项：footprint 是 polygon 走 GiST 索引；区内 DTM 是 NoData 时继续兜底全省 DEM。
-- =============================================================================
CREATE OR REPLACE FUNCTION gis_ground_z(p_geom geometry)
RETURNS double precision
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_dtm_table text;
  v_dtm_reg   regclass;
  v_geom_4326 geometry;
  v_z double precision;
BEGIN
  IF p_geom IS NULL THEN
    RETURN NULL;
  END IF;

  v_geom_4326 := CASE
    WHEN ST_SRID(p_geom) = 0 THEN ST_SetSRID(ST_Force2D(p_geom), 4326)
    WHEN ST_SRID(p_geom) = 4326 THEN ST_Force2D(p_geom)
    ELSE ST_Transform(ST_Force2D(p_geom), 4326)
  END;

  -- 1. 查点落在哪个项目区内（footprint 是 polygon 走 GiST 索引；此处不是栅格，与"rast && 点"不同，无需移除 ST_Intersects）
  SELECT b.dtm_active_table INTO v_dtm_table
  FROM public.gis_tilt_product b
  WHERE b.dtm_active_table IS NOT NULL
    AND ST_Intersects(b.footprint, v_geom_4326)
  LIMIT 1;

  -- 2. 区内：直接读取 DTM 像元，保留 NoData 的 NULL 语义
  IF v_dtm_table IS NOT NULL THEN
    v_dtm_reg := to_regclass(v_dtm_table);
    IF v_dtm_reg IS NOT NULL THEN
      EXECUTE format($sql$
        SELECT ST_Value(r.rast, 1, $1)
        FROM %s AS r
        WHERE r.rast IS NOT NULL
          AND r.rast && $1
          -- 同上：跳过 float4 误命中的缝隙瓦片，否则区内点会被误兜底到省 DEM
          AND ST_Value(r.rast, 1, $1) IS NOT NULL
        ORDER BY r.rid
        LIMIT 1
      $sql$, v_dtm_reg)
      INTO v_z
      USING v_geom_4326;
    END IF;
    IF v_z IS NOT NULL THEN
      RETURN v_z;
    END IF;
    -- 区内 DTM 是 NoData，继续兜底全省 DEM
  END IF;

  -- 3. 区外 或 区内 NoData → 全省 DEM
  RETURN ST_Z(public.gis_dem_elevation_base(p_geom, 'public.gis_dem_henan'));
END;
$$;

COMMENT ON FUNCTION gis_ground_z IS '统一地面高程入口：区内走精细 DTM，区外/NoData 兜底走全省 gis_dem_henan';
~~~

### 7.3 建筑相对高度

~~~sql
SELECT
  ST_Z(public.gis_dem_elevation_base(p_geom, active_table)) AS dsm_z,
  public.gis_ground_z(p_geom)                               AS ground_z,
  ST_Z(public.gis_dem_elevation_base(p_geom, active_table))
    - public.gis_ground_z(p_geom)                            AS building_height_m
FROM public.gis_tilt_product
WHERE project_id = '2c95908e958f3b75019593551f520126' AND block_code = 'default';
~~~

### 7.3.1 建筑高度清单（DSM 校准）

按"项目"一次性拉出所有建筑的**标称高度**和**DSM 反推真实高度**，用于校验矢量数据里 `height` 不准的部分。复用现有 `gis_buildings_<project_id>`、`gis_dem_elevation_base`、`gis_ground_z`，不新建表、不改 `gis_mark_buildings`。

~~~sql
SELECT gis_drop_function('gis_building_height_report');

-- =============================================================================
-- 函数介绍：gis_building_height_report
-- 主要作用：输出项目区内所有建筑的标称/校准高度清单，用于校验矢量数据里 height 不准的部分。
-- 入参说明：p_project_id 为项目ID（32位hex），用于定位 gis_buildings_<project_id> 和 gis_tilt_product。
-- 返回说明：返回 building_id / height_numeric（矢量标称）/ height_real（DSM屋顶Z - 地面Z），按 height_real 倒序。
-- 注意事项：DSM 屋顶 Z 用 ST_Clip + ST_SummaryStats 取 max；地面 Z 用 gis_ground_z（区内走精细 DTM，区外兜底全省）。
-- =============================================================================
CREATE OR REPLACE FUNCTION gis_building_height_report(
    p_project_id VARCHAR
)
RETURNS TABLE (
    building_id    text,
    height_numeric numeric,
    height_real    real
)
LANGUAGE plpgsql STABLE AS $$
DECLARE
    v_project_id      TEXT;
    v_building_table TEXT;
    v_dsm_table      TEXT;
    v_dsm_reg        REGCLASS;
    v_footprint      GEOMETRY;
BEGIN
    -- 1. 拼出项目建筑表名 + 取项目区的 DSM 表和外廓
    v_project_id := regexp_replace(btrim(p_project_id), '[^0-9a-zA-Z_]', '', 'g');
    IF v_project_id IS NULL OR v_project_id !~ '^[0-9a-fA-F]{32}$' THEN
        RAISE EXCEPTION 'project_id 必须是 32 位十六进制串';
    END IF;
    v_building_table := format('%I.%I', current_schema(), 'gis_buildings_' || v_project_id);

    SELECT b.active_table, b.footprint
      INTO v_dsm_table, v_footprint
    FROM public.gis_tilt_product b
    WHERE b.project_id = v_project_id
      AND b.block_code = 'default';

    IF v_dsm_table IS NULL THEN
        RAISE EXCEPTION '项目未配置：%', v_project_id;
    END IF;
    v_dsm_reg := to_regclass(v_dsm_table);
    IF v_dsm_reg IS NULL THEN
        RAISE EXCEPTION 'DSM active 表不存在：%', v_dsm_table;
    END IF;

    -- 2. 逐建筑输出：用 DSM 与建筑面的交集 max 当屋顶Z，中心点 gis_ground_z 当地面Z
    RETURN QUERY EXECUTE format($sql$
        SELECT
          b.id::text,
          b.height::numeric,
           (
             COALESCE(
               (SELECT MAX((ST_SummaryStats(ST_Clip(r.rast, 1, b.geom, true), 1, true)).max)
                FROM %s r
                WHERE r.rast && b.geom
               ),
               ST_Z(public.gis_dem_elevation_base(ST_Centroid(b.geom), %L))
             )
            - public.gis_ground_z(ST_Centroid(b.geom))
          )::real AS height_real
        FROM %s b
        WHERE b.geom && $1
        ORDER BY height_real DESC NULLS LAST
        $sql$, v_dsm_reg, v_dsm_reg, v_building_table)
        USING v_footprint;
END;
$$;

COMMENT ON FUNCTION gis_building_height_report IS
  '按项目输出建筑标称高度和DSM校准真实高度（DSM屋顶Z - 地面Z）';

-- 调用示例（project_id 为 32 位十六进制串，与 gis_buildings_<project_id> / gis_grid_nodes_<project_id> 表名后缀一致）：
-- SELECT * FROM public.gis_building_height_report('2c95908e958f3b75019593551f520126');
~~~

### 7.4 速查：什么时候用哪个源

1. **还没飞过的项目区**：自动走全省 DEM（无需手动判断）
2. **已飞过的项目区内**：自动走精细 DTM（无需手动判断）
3. **已飞过的项目区内 DSM**：用 `gis_dem_elevation_base(geom, active_table)` 取当前生效 DSM
4. **想知道某点的最终地面高程**：直接调 `gis_ground_z(geom)`，自动选源

## 8. 网格生成：复用 `gis_grid_nodes_<project_id>`

现有三维网格表已经存在，本期倾斜只负责**写入 DSM 阻塞位**，不再新建 `grid_cell`、`cost_layer`、`obstacle` 这些表。网格表不存在时，先调用 `gis_generate_3d_grid()` 生成，再执行本节的打标函数。

阻塞位约定：

1. **`block_mask & 1`**
   - 位：`block_mask & 1`
   - 含义：电子围栏
   - 由谁写入：`3.2电子围栏打标记.sql`
2. **`block_mask & 2`**
   - 位：`block_mask & 2`
   - 含义：建筑
   - 由谁写入：`4.2建筑标记.sql` 的 `gis_mark_buildings`
3. **`block_mask & 8`**
   - 位：`block_mask & 8`
   - 含义：**倾斜摄影 DSM 障碍（本期新增）**
   - 由谁写入：本节新增的 `gis_mark_dsm_obstacle`
4. **`block_mask & 4`**
   - 位：`block_mask & 4`
   - 含义：地形或地物障碍
   - 由谁写入：现有地形模块

新增一个最小函数，按项目和 clearance 把 DSM 命中的体素写到 `block_mask & 8`：

~~~sql
SELECT gis_drop_function('gis_mark_dsm_obstacle');

-- =============================================================================
-- 函数介绍：gis_mark_dsm_obstacle
-- 主要作用：按项目当前生效 DSM，把项目网格中位于 DSM 下方（含净空）的体素标记为倾斜摄影障碍。
-- 入参说明：p_project_id 为项目ID（32位hex），用于定位 gis_grid_nodes_<project_id> 和 gis_tilt_product；
--          p_clearance 为飞行净空（米），默认 15，网格点 alt <= dsm_z + clearance 即视为障碍。
-- 返回说明：返回 code / table_name / msg / count，count 为本次新标记的体素数。
-- 注意事项：先清旧 block_mask & ~8 再写新 hit；block_mask & 8 由本函数独占维护。
-- =============================================================================
CREATE OR REPLACE FUNCTION gis_mark_dsm_obstacle(
    p_project_id VARCHAR,
    p_clearance DOUBLE PRECISION DEFAULT 15
)
RETURNS TABLE (code integer, table_name text, msg text, count bigint)
LANGUAGE plpgsql
AS $$
DECLARE
    v_start_time timestamptz := clock_timestamp();
    v_project_id TEXT;
    v_dsm_table TEXT;
    v_dsm_reg REGCLASS;
    v_grid_table TEXT;
    v_grid_reg REGCLASS;
    v_footprint GEOMETRY;
    v_cleared_rows BIGINT := 0;
    v_marked_rows BIGINT := 0;
    v_log_sql text;
BEGIN
    v_log_sql := format('SELECT * FROM public.gis_mark_dsm_obstacle(%L, %s);',
        p_project_id, COALESCE(p_clearance::text, 'NULL'));

    v_project_id := regexp_replace(btrim(p_project_id), '[^0-9a-fA-F]', '', 'g');
    IF v_project_id IS NULL OR v_project_id !~ '^[0-9a-fA-F]{32}$' THEN
        code := 400;
        table_name := NULL;
        msg := format('参数错误：project_id 必须是 32 位十六进制串，执行时间 %s 秒', ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    IF p_clearance IS NULL OR p_clearance < 0 THEN
        code := 400;
        table_name := NULL;
        msg := format('参数错误：clearance 必须是大于等于 0 的数值，执行时间 %s 秒', ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    -- 同一项目不能并发打标，锁只在当前事务内有效
    PERFORM pg_advisory_xact_lock(hashtextextended('gis_dsm_mark:' || v_project_id, 0));

    -- 1. 取当前生效 DSM 表和项目区范围。footprint 用于限定本期重写范围。
    SELECT active_table, footprint INTO v_dsm_table, v_footprint
    FROM public.gis_tilt_product
    WHERE project_id = v_project_id AND block_code = 'default';

    IF v_dsm_table IS NULL THEN
        code := 400;
        table_name := NULL;
        msg := format('参数错误：项目未配置 gis_tilt_product：%s，执行时间 %s 秒', v_project_id, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;
    IF v_footprint IS NULL OR NOT ST_IsValid(v_footprint) THEN
        code := 400;
        table_name := NULL;
        msg := format('参数错误：项目 footprint 无效：%s，执行时间 %s 秒', v_project_id, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    v_dsm_reg := to_regclass(v_dsm_table);
    IF v_dsm_reg IS NULL THEN
        code := 404;
        table_name := NULL;
        msg := format('DSM active 表不存在：%s，执行时间 %s 秒', v_dsm_table, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    v_grid_table := 'gis_grid_nodes_' || v_project_id;
    table_name := v_grid_table;
    v_grid_reg := to_regclass(format('%I.%I', current_schema(), v_grid_table));
    IF v_grid_reg IS NULL THEN
        code := 404;
        msg := format('网格表不存在：%s.%s，执行时间 %s 秒', current_schema(), v_grid_table, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    -- 2. 清理整张项目网格表中的旧 bit 8。bit 8 只由本函数维护，整表清理可覆盖重飞后缩小的范围。
    EXECUTE format(
        'UPDATE %I.%I n
         SET block_mask = COALESCE(n.block_mask, 0) & ~8,
             is_flyable = ((COALESCE(n.block_mask, 0) & ~8) = 0)
         WHERE (COALESCE(n.block_mask, 0) & 8) <> 0',
        current_schema(), v_grid_table
    );
    GET DIAGNOSTICS v_cleared_rows = ROW_COUNT;

    -- 3. 采样当前 DSM，命中则置 block_mask & 8，并让 A* 看到不可飞
    EXECUTE format($sql$
        WITH hits AS MATERIALIZED (
          SELECT n.id,
                 s.dsm_z
          FROM %I.%I AS n
          LEFT JOIN LATERAL (
            SELECT ST_Value(r.rast, 1, n.geom2d) AS dsm_z
            FROM %s AS r
            WHERE r.rast IS NOT NULL
              AND r.rast && n.geom2d
              -- float4 bbox 会在瓦片缝隙处误命中相邻瓦片（ST_Value 越界返回 NULL），跳过它，避免网格点被漏标
              AND ST_Value(r.rast, 1, n.geom2d) IS NOT NULL
            ORDER BY r.rid
            LIMIT 1
          ) AS s ON true
          WHERE n.geom2d && $1
        )
        UPDATE %I.%I AS n
        SET block_mask = COALESCE(n.block_mask, 0) | 8,
            is_flyable = false
        FROM hits AS h
        WHERE n.id = h.id
          AND h.dsm_z IS NOT NULL
          AND n.alt <= h.dsm_z + $2
    $sql$, current_schema(), v_grid_table, v_dsm_reg, current_schema(), v_grid_table)
    USING v_footprint, p_clearance;
    GET DIAGNOSTICS v_marked_rows = ROW_COUNT;
    EXECUTE format('ANALYZE %I.%I', current_schema(), v_grid_table);

    code := 200;
    count := v_marked_rows;
    msg := format('DSM 障碍已写入 %s.%s，bit=8，clearance=%s，清理=%s，新增=%s，执行时间 %s 秒',
        current_schema(), v_grid_table, p_clearance, v_cleared_rows, v_marked_rows,
        ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
    RETURN NEXT;
END;
$$;

COMMENT ON FUNCTION gis_mark_dsm_obstacle IS '按项目当前生效 DSM 表，把下方体素标记为倾斜摄影障碍（block_mask & 8），并同步 is_flyable';
~~~

路径经过的体素是否显示为蓝色，由前端读取 `gis_grid_nodes_<project_id>` 时按路径覆盖范围过滤即可，不需要专门往表里写 `display_class = 'BLUE'`。

### 8.1 给 Cesium 的网格接口

后端必须按视域返回网格，不返回整张表：

~~~sql
SELECT x, y, z, lon, lat, alt, block_mask, is_flyable
FROM gis_grid_nodes_<project_id>
WHERE geom2d && ST_MakeEnvelope($3, $4, $5, $6, 4326)
  AND (block_mask & 63) > 0       -- 返回带已知阻塞位的体素
ORDER BY z, y, x
LIMIT $7;
~~~

`gis_grid_nodes_<project_id>` 是动态表名，不能使用普通 SQL 参数绑定。后端必须先按项目编码白名单校验，再用服务端的安全标识符拼接表名。经度、纬度、层级和数量仍然使用参数绑定。

建议返回字段（前端按位着色）：

~~~json
{
  "project": "2c95908e958f3b75019593551f520126",
  "gridTable": "gis_grid_nodes_2c95908e958f3b75019593551f520126",
  "blocks": [
    {"block": "default", "period": "202612", "table": "public.gis_dsm_2c95908e958f3b75019593551f520126_active"}
  ],
  "cells": [
    {"x": <x>, "y": <y>, "z": 60, "block_mask": 8, "is_flyable": false},
    {"x": <x+step>, "y": <y>, "z": 60, "block_mask": 10, "is_flyable": false}
  ]
}
~~~

前端按 `block_mask` 位着色（位定义见上表）：`&1` 围栏、`&2` 建筑、`&8` DSM 障碍，路径点按轨迹另绘。

## 9. 自动入库与展示流程

**触发时机**：无人机飞回来 → WebODM 处理成倾斜成果（DSM / 点云 / 3D Tiles）→ 自动触发本流程。不是定期重飞。

### 9.1 一次自动入库的标准动作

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

### 9.2 回滚

双表模式不保留历史栅格表，回滚依赖成果归档中的上一期文件。回滚前先停止该项目的自动入库任务，避免新任务覆盖 staging。

~~~text
1. 从文件系统或对象存储取回上一期 dsm.tif、dtm.tif 和期次信息
2. 重新执行 6.1 导入到 staging，并执行完整验收
3. 执行 `gis_tilt_swap(project_id, previous_period)`
4. 重跑 `gis_mark_dsm_obstacle`、电子围栏、建筑打标和路径规划
5. 确认前端已经收到新的 `tilt:block.swap` 事件后，再恢复自动入库任务
~~~

### 9.3 首次飞 / 重飞 两种场景

1. **首次飞（项目没历史 active）**：正常走 6.1 / 6.2，6.2 里的 DROP 语句因表不存在自动跳过，`gis_tilt_product` 走 INSERT 新行
2. **重飞同一片区域**：6.2 的 DROP + RENAME 正常执行，`gis_tilt_product` 走 ON CONFLICT 更新，表名不变，只更新 `active_period` 和 `footprint`
3. **staging 验证不通过**：直接 DROP staging，active 表保持不动，业务不中断

## 10. PG 验收顺序

~~~text
1. postgis / postgis_raster 扩展已启用
2. 新一期 DSM Raster SRID、分辨率、范围和高程检查通过
3. public.gis_tilt_product 已有该项目记录，active_table 指向新一期
4. gis_ground_z(geom) 在项目区内/区外/NoData 三种场景都能返回正确高程
5. gis_mark_dsm_obstacle() 能把 block_mask & 8 写入 gis_grid_nodes_<project_id>，并同步 is_flyable
6. gis_astar_3d_flight_plan() 能基于更新后的 is_flyable 返回路径
7. 切换期次后旧 block_mask & 8 已被清理，不会残留
8. 接口按 bbox 只返回带障碍位的体素
9. Cesium 能加载模型、障碍网格和路径
10. staging 失败时 active 表保持不动，业务不中断
~~~

### 10.1 数据库和 active 配置检查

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

### 10.2 高程和阻塞位检查

~~~sql
-- 选择项目区内一个点和项目区外一个点。若 DTM 存在，再选择一个已知 NoData 点。
WITH sample AS (
  SELECT
    ST_PointOnSurface(footprint) AS inside_geom,
    ST_SetSRID(ST_Point(<outside_lon>, <outside_lat>), 4326) AS outside_geom
  FROM public.gis_tilt_product
  WHERE project_id = '2c95908e958f3b75019593551f520126' AND block_code = 'default'
)
SELECT public.gis_ground_z(inside_geom) AS inside_ground_z,
       public.gis_ground_z(outside_geom) AS outside_ground_z
FROM sample;

SELECT block_mask,
       is_flyable,
       COUNT(*) AS node_count
FROM public.gis_grid_nodes_<project_id>
GROUP BY block_mask, is_flyable
ORDER BY block_mask;

SELECT COUNT(*) AS inconsistent_flyable_rows
FROM public.gis_grid_nodes_<project_id>
WHERE is_flyable IS DISTINCT FROM (COALESCE(block_mask, 0) = 0);

SELECT COUNT(*) AS dsm_nodes,
       COUNT(*) FILTER (WHERE is_flyable = false) AS dsm_blocked_nodes
FROM public.gis_grid_nodes_<project_id>
WHERE (COALESCE(block_mask, 0) & 8) <> 0;
~~~

`inconsistent_flyable_rows` 应为 0。若切换后旧区域仍有 bit 8，检查 `gis_mark_dsm_obstacle` 是否对完整项目网格执行过清理，再重跑路径规划。

### 10.3 接口和前端检查

1. 后端使用同一个 `project_id` 查询网格、调用 A* 和返回路径。
2. 网格接口带 bbox 和 limit，响应中返回 `block_mask` 与 `is_flyable`。
3. A* 返回失败时，前端显示失败原因并保留现有障碍图层，不把直线结果当作避障路径。
4. Cesium 中抽查一个 bit 8 体素，确认其经纬度、高程和 DSM 栅格位置一致。
5. 只有数据库切换、打标和路径规划全部成功后，才发送 `tilt:block.swap` 事件。

## 11. 更新全省/全区粗底图 `gis_dem_henan` 的方案

> 这是可选的反向方案。它会把精细 DTM 物理回写到全省/全区粗底图 `gis_dem_henan` 对应范围（表名 `henan` 为历史遗留，不代表部署区域一定是河南，见第 3 节命名提醒）。
> 默认使用第 7 节的叠加查询。只有在确认所有依赖 `gis_dem_henan` 的业务都需要物理覆盖时，才执行本节。

### 11.1 与叠加查询方案的取舍

1. **叠加查询（第 7 节已实现）**
   - 优点：不污染全省 DEM，回滚零成本
   - 缺点：调用方需切到 `gis_ground_z()` 才享受到精细数据
2. **物理覆盖（本节）**
   - 优点：现有所有读 `gis_dem_henan` 的函数无需改动，自动生效
   - 缺点：**不可逆**，更新前必须备份被覆盖范围；不同分辨率需要重采样
   - **读取规则**：`gis_ground_z()` 在项目区内优先读取精细 DTM，因此物理覆盖不会改变 `gis_ground_z()` 的结果

### 11.2 更新思路

1. 当前部署的全省底图 `gis_dem_henan` 通常是 **EPSG:32650**，飞行产出的 `dtm.tif` 通常是 **EPSG:4326**，实际值以栅格元数据查询结果为准
2. 更新前必须先把 DTM 投影重采样到 `gis_dem_henan` 的实际 SRID，不能写死 SRID
3. 用 `ST_MapAlgebra` 表达式把目标范围内的有效像元覆盖成新 DTM 的值，并保留新 DTM NoData 对应的原值
4. 一个事务里完成备份、覆盖、统计信息刷新和抽样校验。校验失败时回滚事务

### 11.3 统一更新函数 `gis_dem_patch_update()`

~~~sql
SELECT gis_drop_function('gis_dem_patch_update');

-- =============================================================================
-- 函数介绍：gis_dem_patch_update
-- 主要作用：把 gis_tilt_product 中项目的精细 DTM，物理覆盖回全省底图 gis_dem_henan。
-- 入参说明：p_project_id 为项目ID（32位hex）；p_buffer_m 为缓冲距离（米），默认 0；
--          p_do_backup 是否先备份被覆盖范围的旧 DEM，默认 true。
-- 返回说明：返回 code / table_name / msg / count，count 为被覆盖的切片行数。
-- 注意事项：dtm_active_table 必须已存在且已验证；函数内部自动投影 DTM 到 gis_dem_henan 的实际 SRID；
--          分辨率不同时按目标栅格重采样（最近邻）。
-- =============================================================================
CREATE OR REPLACE FUNCTION gis_dem_patch_update(
    p_project_id VARCHAR,
    p_buffer_m DOUBLE PRECISION DEFAULT 0,
    p_do_backup BOOLEAN DEFAULT true
)
RETURNS TABLE (code integer, table_name text, msg text, count bigint)
LANGUAGE plpgsql
AS $$
DECLARE
    v_start_time timestamptz := clock_timestamp();
    v_project_id     TEXT;
    v_dtm_table      TEXT;
    v_dtm_reg        REGCLASS;
    v_footprint      GEOMETRY;
    v_patch_geom     GEOMETRY;
    v_source_geom    GEOMETRY;
    v_henan_srid     INTEGER;
    v_dtm_srid       INTEGER;
    v_dtm_rast       RASTER;
    v_backup_table   TEXT;
    v_affected_rows  BIGINT := 0;
    v_log_sql text;
BEGIN
    v_log_sql := format('SELECT * FROM public.gis_dem_patch_update(%L, %s, %L);',
        p_project_id, COALESCE(p_buffer_m::text, 'NULL'), p_do_backup);

    v_project_id := regexp_replace(btrim(p_project_id), '[^0-9a-fA-F]', '', 'g');
    IF v_project_id IS NULL OR v_project_id !~ '^[0-9a-fA-F]{32}$' THEN
        code := 400;
        table_name := NULL;
        msg := format('参数错误：project_id 必须是 32 位十六进制串，执行时间 %s 秒', ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    -- 1. 取项目的 dtm_active_table 和 footprint
    SELECT b.dtm_active_table, b.footprint INTO v_dtm_table, v_footprint
    FROM public.gis_tilt_product b
    WHERE b.project_id = v_project_id
      AND b.block_code = 'default';

    IF v_dtm_table IS NULL THEN
        code := 400;
        table_name := NULL;
        msg := format('参数错误：项目未配置 DTM：%s，执行时间 %s 秒', v_project_id, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;
    IF v_footprint IS NULL OR NOT ST_IsValid(v_footprint) THEN
        code := 400;
        table_name := NULL;
        msg := format('参数错误：项目 footprint 无效：%s，执行时间 %s 秒', v_project_id, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;
    table_name := v_dtm_table;

    v_dtm_reg := to_regclass(v_dtm_table);
    IF v_dtm_reg IS NULL THEN
        code := 404;
        msg := format('DTM active 表不存在：%s，执行时间 %s 秒', v_dtm_table, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;
    IF p_buffer_m IS NULL OR p_buffer_m < 0 THEN
        code := 400;
        msg := format('参数错误：buffer_m 必须是大于等于 0 的数值，执行时间 %s 秒', ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    -- 2. 取目标 DEM 和源 DTM 的实际 SRID
    SELECT ST_SRID(rast) INTO v_henan_srid
    FROM public.gis_dem_henan
    LIMIT 1;

    EXECUTE format('SELECT ST_SRID(rast) FROM %s LIMIT 1', v_dtm_reg)
      INTO v_dtm_srid;
    IF v_henan_srid IS NULL OR v_dtm_srid IS NULL THEN
        code := 500;
        msg := format('目标 DEM 或项目 DTM 缺少有效 SRID，执行时间 %s 秒', ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    -- 3. footprint 加缓冲（米），分别转换到目标和源栅格 SRID
    v_patch_geom := ST_Transform(
        ST_Buffer(v_footprint::geography, p_buffer_m)::geometry,
        v_henan_srid
    );
    v_source_geom := ST_Transform(v_patch_geom, v_dtm_srid);

    -- 4. 可选：备份被覆盖范围的旧 DEM 到临时表
    IF p_do_backup THEN
        v_backup_table := format('gis_dem_henan_bak_%s_%s',
                                 v_project_id, to_char(now(), 'YYYYMMDDHH24MISS'));
        EXECUTE format(
            'CREATE TABLE %I.%I AS
             SELECT rid, rast FROM public.gis_dem_henan
             WHERE ST_Intersects(ST_ConvexHull(rast), $1)', current_schema(), v_backup_table
        ) USING v_patch_geom;
    END IF;

    -- 5. 把项目 DTM 投影到目标 SRID，合并成一张单栅格
    EXECUTE format(
        'SELECT ST_Union(ST_Transform(r.rast, %s))
           FROM %s r
          WHERE ST_Intersects(ST_ConvexHull(r.rast), $1)',
        v_henan_srid, v_dtm_reg
    ) INTO v_dtm_rast USING v_source_geom;

    IF v_dtm_rast IS NULL THEN
        code := 500;
        msg := format('DTM 投影合并失败，未更新，执行时间 %s 秒', ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    -- 6. 逐切片覆盖：把 v_dtm_rast 重采样到每个目标切片的分辨率。
    --    DTM 有效像元覆盖原值，DTM NoData 像元保留原值。
    WITH target AS (
        SELECT rid, rast FROM public.gis_dem_henan
        WHERE ST_Intersects(ST_ConvexHull(rast), v_patch_geom)
    )
    UPDATE public.gis_dem_henan h
    SET rast = ST_MapAlgebra(
                 h.rast,
                 1,
                 ST_Resample(v_dtm_rast, h.rast, 'NearestNeighbor'),
                 1,
                 'CASE WHEN [rast2.val] IS NULL THEN [rast1.val] ELSE [rast2.val] END',
                 '32BF',
                 'UNION'
               )
    FROM target t
    WHERE h.rid = t.rid;
    GET DIAGNOSTICS v_affected_rows = ROW_COUNT;

    -- 7. 刷新所有切片的空间统计
    ANALYZE public.gis_dem_henan;

    code := 200;
    count := v_affected_rows;
    msg := format('已用 %s 覆盖 gis_dem_henan 范围 %s（%s 行切片）；备份表 %s，执行时间 %s 秒',
        v_dtm_table, v_patch_geom::text, v_affected_rows,
        COALESCE(v_backup_table, '无'),
        ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
    RETURN NEXT;
END;
$$;

COMMENT ON FUNCTION gis_dem_patch_update IS
  '把项目的精细 DTM 物理回写到全省 gis_dem_henan；调用前请确认业务已切换或叠加查询已停用';
~~~

### 11.4 调用方式

~~~sql
-- 先在事务外确认返回的备份表名，再执行后续校验
SELECT * FROM public.gis_dem_patch_update('2c95908e958f3b75019593551f520126', 5, true);
-- 返回 code=200，msg 里包含被覆盖行数和备份表名
~~~

执行前检查 `gis_dem_henan` 的 SRID、分辨率和备份磁盘空间。函数只覆盖与项目范围相交的现有切片，不会自动扩展全省栅格边界。

### 11.5 回滚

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

### 11.6 风险与注意事项

1. 覆盖会改变所有读取 `gis_dem_henan` 的业务结果。必须保留备份表，确认验收通过后再删除。
2. DTM 通常为厘米级，`gis_dem_henan` 可能为米级。覆盖时按目标栅格分辨率重采样，结果不等同于保留原始 DTM 分辨率。
3. 项目范围边缘可能出现高程跳变。需要缓冲时使用米制 `p_buffer_m`，并在覆盖前检查缓冲范围是否误伤相邻项目。
4. `gis_ground_z()` 在项目区内优先读取精细 DTM。物理覆盖不会改变该函数的项目区结果。
5. 大范围切片更新会产生较大 IO。建议先在副本库用同样的 PostGIS 版本执行并记录耗时。

## 12. 倾斜数据的其他使用扩展

除了写 `block_mask & 8` 障碍位之外，同一套 DSM / DTM 栅格还可以支撑以下扩展场景，全部**复用现有 active 表**，不需要重新导入。

### 12.1 建筑高度校准（已有函数）

- **入口**：`SELECT * FROM public.gis_building_height_report(<project_id>);`
- **能干嘛**：列出项目区内每栋建筑的矢量标称高度 vs DSM 反推真实高度，找出矢量 `height` 字段不准的建筑
- **典型用法**：
  1. 找出最高的几栋建筑，核对矢量数据是否漏了层数
  2. 找出 `height_real` 为 NULL 的建筑（DSM 没覆盖到的），检查 footprint 或栅格导入范围

### 12.2 单点高程查询（前端鼠标悬停用）

```sql
-- 前端 Cesium 鼠标移动时，把经纬度传给后端，返回该点的地面 Z 和屋顶 Z
SELECT
  public.gis_ground_z(ST_SetSRID(ST_MakePoint(<lon>, <lat>), 4326)) AS ground_z,
  ST_Z(public.gis_dem_elevation_base(
    ST_SetSRID(ST_MakePoint(<lon>, <lat>), 4326),
    (SELECT active_table FROM public.gis_tilt_product
      WHERE project_id = '<project_id>' AND block_code = 'default')
  )) AS dsm_z;
```

- **ground_z**：该点的地面海拔（区内走 DTM，区外兜底全省 DEM）
- **dsm_z**：该点的屋顶/地物海拔（DSM）
- **差值**：`dsm_z - ground_z` = 该点的"地物高度"，前端可以拿来画柱状图、标注

### 12.3 任意多边形内的最大地物高度

```sql
-- 给一个任意多边形（比如用户画的勘察范围），返回范围内的最高屋顶 Z
SELECT
  ST_Z(public.gis_dem_elevation_base(
    ST_PointOnSurface(<用户画的多边形>),
    (SELECT active_table FROM public.gis_tilt_product
      WHERE project_id = '<project_id>' AND block_code = 'default')
  )) AS max_dsm_z;
```

- **场景**：用户在前端画一块"我想看这片区域最高多高"，直接返回最高点海拔
- **注意**：如果要更精确的"多边形内最大值"，用 `ST_Clip` + `ST_SummaryStats`（参考 7.3.1 建筑高度函数里的写法）

### 12.4 生成 3D Tiles 给 Cesium 显示真实地形

- **思路**：把项目 active DSM 栅格转成 Cesium 能直接吃的 quantized-mesh 或 3D Tiles
- **工具**：`gdal2tiles`、`tippecanoe`、自建 PostGIS → glTF 管道
- **好处**：前端 Cesium 飞行时能看到真实屋顶起伏，不只是网格点标记
- **复用资源**：直接读 `gis_dsm_<project_id>_active`，不用重新跑 WebODM

### 12.5 施工前的土方量估算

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

### 12.6 积水/汇水分析

- **思路**：用 active DTM 跑 PostGIS 的 `ST_TPI`（地形位置指数）或自建流向分析
- **场景**：找出项目区内的洼地、汇水线，给排水设计提供依据
- **复用**：DTM 栅格已入库，直接 SQL 跑，不用额外数据

### 12.7 多期 DSM 对比（变化检测）

- **现状**：当前设计是"每块只有 active 一张表"，**多期历史不保留**
- **如果以后要做变化检测**（比如"这次飞跟上次飞哪里变了"）：
  1. 在 `gis_tilt_swap` 切换前，把旧 active DSM 备份到 `gis_dsm_<project_id>_bak_<period>`
  2. 切换完成后跑 `ST_MapAlgebra(new.rast, old.rast, '[rast1.val] - [rast2.val]')` 算差值栅格
  3. 差值大于阈值的区域 = 新变化（新建建筑、拆楼、树冠变化）
- **当前不做**：这是有需求时的扩展方向，不在本期落地范围内

---

**以上 12.1 ~ 12.7 全部复用现有 `gis_dsm_<project_id>_active` / `gis_dtm_<project_id>_active` 两张表，不需要新增导入流程。** 哪一个先用就先做哪一个，函数风格跟 6.2 / 7 / 8 节保持一致（`gis_drop_function` + 头部注释块 + `gis_error_log`）。
