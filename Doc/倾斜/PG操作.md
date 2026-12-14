# PG 操作文件：倾斜摄影障碍网格和路径数据

本文件负责把 WebODM 产出的 DSM、点云和模型元数据写入现有 PostgreSQL/PostGIS 库 `ktd_lx_2026gis`，生成三维红色障碍网格、橙色代价区域和蓝色可行路径数据。

**核心原则**：不另起 `uav` schema，不新建整套成果归档表，只在现有体系里新增"项目块 + 期次"两个维度。

## 目录

- [1. 最终目的和实现效果](#1-最终目的和实现效果)
- [2. 前置数据](#2-前置数据)
- [3. 与当前工程的对应关系](#3-与当前工程的对应关系)
- [4. 库和扩展（复用现有）](#4-库和扩展复用现有)
- [5. 分块 + 双表命名规则](#5-分块--双表命名规则)
- [6. DSM / DTM 导入](#6-dsm--dtm-导入)
  - [6.1 raster2pgsql](#61-raster2pgsql照搬-6demmd-流程)
  - [6.2 块配置登记与双表切换](#62-块配置登记与双表切换)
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
  - [9.3 只飞了一小块怎么办](#93-只飞了一小块怎么办)
- [10. PG 验收顺序](#10-pg-验收顺序)
- [11. 更新全省 gis_dem_henan 的方案](#11-更新全省-gis_dem_henan-的方案)
  - [11.1 与叠加查询方案的取舍](#111-与叠加查询方案的取舍)
  - [11.2 更新思路](#112-更新思路)
  - [11.3 统一更新函数 gis_dem_patch_update()](#113-统一更新函数-gis_dem_patch_update)
  - [11.4 调用方式](#114-调用方式)
  - [11.5 回滚](#115-回滚覆盖后悔了)
  - [11.6 风险与注意事项](#116-风险与注意事项)

## 1. 最终目的和实现效果

**最终目的**：把 WebODM 产出的倾斜摄影 DSM 变成可用的三维障碍数据，直接喂给现有路径规划函数，让无人机在真实地形和建筑之上自动算出一条既能飞、又不会撞的航线。

**实现效果**：

1. **数据入库**
   - 环节：数据入库
   - 效果：按"项目块-期次"把 `dsm.tif` 切成栅格表，一块一期一表，可追溯、可回滚
2. **障碍识别**
   - 环节：障碍识别
   - 效果：DSM 低于 `飞行净空` 的体素被打上 `block_mask & 4`，与电子围栏（`&1`）、建筑（`&2`）叠加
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
   - 用途：按"项目块-期次"导入 Raster，生成障碍网格；一块一期一表
2. **`dtm.tif`**
   - 数据：`dtm.tif`
   - 要求：**必须**
   - 用途：按"项目块-期次"导入 Raster（双表模式），用于区块内精细地面高程；区块外/NoData 自动兜底 `public.gis_dem_henan`
3. **点云文件**
   - 数据：`.las` 或 `.laz`
   - 要求：建议
   - 用途：核验高程和补查细小障碍，不入 PG
4. **WebODM 任务参数和质量报告**
   - 数据：WebODM 任务参数和质量报告
   - 要求：**必须留档**
   - 用途：记录成果版本和质量检查结果
5. **规划坐标系和垂直基准**
   - 数据：规划坐标系和垂直基准
   - 要求：**必须确认**
   - 用途：统一 Raster、网格、路径和 Cesium 高程

3D Tiles 文件只由前后端使用，发布方式见 [前后端操作.md](./前后端操作.md) 第 3 节。PG 计算的核心输入是 `dsm.tif`，点云和报告用于检查与追溯。

## 3. 与当前工程的对应关系

当前后端 `backend/api/path_planning.py` 已调用以下数据库函数：

~~~text
gis_generate_3d_grid()
gis_astar_3d_flight_plan()
gis_astar_3d_flight_plan_build()
~~~

已落地的表和规则：

1. **`public.gis_dem_henan`**
   - 现有对象：`public.gis_dem_henan`
   - 说明：全省 DTM/地面高程栅格（**EPSG:32650**，与 11.2 节投影回写保持一致）
2. **`public.bo_electric_fence`**
   - 现有对象：`public.bo_electric_fence`
   - 说明：电子围栏面
3. **`public.bo_ground_ele`**
   - 现有对象：`public.bo_ground_ele`
   - 说明：地面高程标注
4. **`gis_grid_nodes_<project_id>`**
   - 现有对象：`gis_grid_nodes_<project_id>`
   - 说明：项目级三维网格节点表（UNLOGGED，`block_mask`：`&1` 电子围栏、`&2` 建筑、`&4` DSM 障碍）
5. **`gis_dem_elevation_base(geom, dem_table)`**
   - 现有对象：`gis_dem_elevation_base(geom, dem_table)`
   - 说明：DEM 高程统一入口，第二参数可传任意栅格表名

本次倾斜摄影在现有体系上新增以下对象（其余路径规划、电子围栏、建筑打标函数全部沿用）：

1. **`public.tilt_block` 表**：登记每个块的 active DSM/DTM 表名、footprint、期次
2. **每块 4 张栅格表**：`gis_dsm_/gis_dtm_<proj>_<block>_active/staging`（DSM + DTM 各一张 active、一张 staging）
3. **`gis_ground_z(geom)`**：统一地面高程选源，块内走精细 DTM、块外兜底全省 DEM
4. **`gis_mark_dsm_obstacle(...)`**：按块当前生效 DSM 写 `block_mask & 4`
5. **`gis_building_height_report(...)`**：按块输出建筑标称高度与 DSM 校准真实高度（见 7.3.1）
6. **`gis_dem_patch_update(...)`**：可选，把块 DTM 物理回写全省 gis_dem_henan（见第 11 节）

## 4. 库和扩展（复用现有）

~~~sql
-- 直接使用现有库，不再 CREATE DATABASE uav_gis
-- 现有库已经启用，只在新装环境时执行：
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS postgis_raster;
~~~

1. **数据库**
   - 项：数据库
   - 现有值：`ktd_lx_2026gis`
2. **主机**
   - 项：主机
   - 现有值：`192.168.110.6:5432`
3. **用户**
   - 项：用户
   - 现有值：`zhuoyi`
4. **默认 SRID**
   - 项：默认 SRID
   - 现有值：**EPSG:4326**（与电子围栏、DEM 一致，不再使用 32649）
5. **垂直基准**
   - 项：垂直基准
   - 现有值：必须在项目字典里注明（正高 / 相对高 / 椭球高）

## 5. 分块 + 双表命名规则

每块只维护四张表：DSM 两张 + DTM 两张。一张**最终生效**、一张**本次更新待切换**，不做历史多期堆叠，避免数据库膨胀。

~~~text
-- 最终生效表（切换后读这张）
public.gis_dsm_<project>_<block>_active
public.gis_dtm_<project>_<block>_active

-- 本次更新临时表（新一期先导入这里，验证通过再切换）
public.gis_dsm_<project>_<block>_staging
public.gis_dtm_<project>_<block>_staging
~~~

1. **`<project>`**
   - 要素：`<project>`
   - 示例：`proj01`（项目缩写）
   - 说明：项目缩写，小写英文
2. **`<block>`**
   - 要素：`<block>`
   - 示例：`b01`
   - 说明：项目内的块编号，一次航飞可能只覆盖 `b01`、`b02` 中的一块

示例：

1. **`public.gis_dsm_proj01_b01_active`**
   - 表名：`public.gis_dsm_proj01_b01_active`
   - 含义：proj01 项目 b01 块当前最终生效的 DSM，网格计算读这张
2. **`public.gis_dtm_proj01_b01_active`**
   - 表名：`public.gis_dtm_proj01_b01_active`
   - 含义：proj01 项目 b01 块当前最终生效的 DTM，区块内精细地面高程
3. **`public.gis_dsm_proj01_b01_staging`**
   - 表名：`public.gis_dsm_proj01_b01_staging`
   - 含义：proj01 项目 b01 块本次新入库的临时 DSM，验证通过后切换成 active
4. **`public.gis_dtm_proj01_b01_staging`**
   - 表名：`public.gis_dtm_proj01_b01_staging`
   - 含义：proj01 项目 b01 块本次新入库的临时 DTM

**块的外廓**（footprint）用一张配置表登记：

~~~sql
-- 倾斜项目块配置：记录 active 表和元数据，staging 表名按规则推导
CREATE TABLE IF NOT EXISTS public.tilt_block (
  id bigserial PRIMARY KEY,
  project_code text NOT NULL,
  block_code text NOT NULL,
  footprint geometry(Polygon, 4326) NOT NULL,
  active_period text NOT NULL,              -- 当前 active 表对应的期次，例如 '202612'
  active_table  text NOT NULL,             -- 当前生效 DSM 表名，例如 'public.gis_dsm_proj01_b01_active'
  dtm_active_table text,                  -- 当前生效 DTM 表名，例如 'public.gis_dtm_proj01_b01_active'
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (project_code, block_code)
);
CREATE INDEX IF NOT EXISTS idx_tilt_block_geom ON public.tilt_block USING gist (footprint);

-- 表和字段注释
COMMENT ON TABLE public.tilt_block IS '倾斜摄影项目块配置：每个块对应一张 active DSM 和一张 active DTM 栅格表';
COMMENT ON COLUMN public.tilt_block.id IS '主键';
COMMENT ON COLUMN public.tilt_block.project_code IS '项目缩写，如 proj01';
COMMENT ON COLUMN public.tilt_block.block_code IS '块编号，如 b01；一次航飞可能只覆盖一块';
COMMENT ON COLUMN public.tilt_block.footprint IS '块外廓范围，EPSG:4326';
COMMENT ON COLUMN public.tilt_block.active_period IS '当前 active 表对应的期次，格式 YYYYMM';
COMMENT ON COLUMN public.tilt_block.active_table IS '当前生效 DSM 栅格表全名，如 public.gis_dsm_proj01_b01_active';
COMMENT ON COLUMN public.tilt_block.dtm_active_table IS '当前生效 DTM 栅格表全名；为空表示该块没入过 DTM，走全省 gis_dem_henan 兜底';
COMMENT ON COLUMN public.tilt_block.updated_at IS '最近一次切换时间';
~~~

## 6. DSM / DTM 导入

### 6.1 raster2pgsql（照搬 6.DEM.md 流程）

普通 PowerShell 窗口执行（不要在 PS5 里直接 `>` 重定向）：

~~~powershell
# 第 0 步：先清上一期残留的 staging（上次验证失败时可能没切），避免 raster2pgsql 报"表已存在"
cmd /c "set PGPASSWORD=Ktd@postSQL@2026!@#&& psql -h 192.168.110.6 -p 5432 -U zhuoyi -d ktd_lx_2026gis -c ""DROP TABLE IF EXISTS public.gis_dsm_proj01_b01_staging; DROP TABLE IF EXISTS public.gis_dtm_proj01_b01_staging;"""

# 第 1 步：生成 SQL（DSM 和 DTM 各自导入到 staging 表）
cmd /c "raster2pgsql -s 4326 -I -C -M -t 256x256 ""D:\tilt\<proj01>\b01\dsm.tif"" public.gis_dsm_proj01_b01_staging > D:\tilt\<proj01>\b01\gis_dsm_proj01_b01_staging.sql"
cmd /c "raster2pgsql -s 4326 -I -C -M -t 256x256 ""D:\tilt\<proj01>\b01\dtm.tif"" public.gis_dtm_proj01_b01_staging > D:\tilt\<proj01>\b01\gis_dtm_proj01_b01_staging.sql"

# 第 2 步：导入 staging 表
cmd /c "set PGPASSWORD=Ktd@postSQL@2026!@#&& psql -h 192.168.110.6 -p 5432 -U zhuoyi -d ktd_lx_2026gis -f D:\tilt\<proj01>\b01\gis_dsm_proj01_b01_staging.sql"
cmd /c "set PGPASSWORD=Ktd@postSQL@2026!@#&& psql -h 192.168.110.6 -p 5432 -U zhuoyi -d ktd_lx_2026gis -f D:\tilt\<proj01>\b01\gis_dtm_proj01_b01_staging.sql"

# 第 3 步：验证切片数
cmd /c "set PGPASSWORD=Ktd@postSQL@2026!@#&& psql -h 192.168.110.6 -p 5432 -U zhuoyi -d ktd_lx_2026gis -c ""SELECT COUNT(*) FROM public.gis_dsm_proj01_b01_staging;"""
cmd /c "set PGPASSWORD=Ktd@postSQL@2026!@#&& psql -h 192.168.110.6 -p 5432 -U zhuoyi -d ktd_lx_2026gis -c ""SELECT COUNT(*) FROM public.gis_dtm_proj01_b01_staging;"""
~~~

必须确认 SRID、像元大小、NoData 和范围；坐标错误时重新生成 Raster，不要只修改数据库 SRID 标签。staging 验证不通过则 DROP 掉重来，不切换。

### 6.2 块配置登记与双表切换

staging 表验证通过后，在一个事务里完成切换。**DSM 永远切换；DTM 是否切换取决于本次是否重新生成了 dtm.tif**——没生成的话，旧 active 保持不动，避免把还有效的 DTM 表 DROP 掉。

~~~sql
-- 事务：DSM 必切；DTM 按本次是否有 staging 决定
BEGIN;

-- 1. DSM：旧 active → DROP，staging → RENAME
DROP TABLE IF EXISTS public.gis_dsm_proj01_b01_active;
ALTER TABLE public.gis_dsm_proj01_b01_staging RENAME TO gis_dsm_proj01_b01_active;

-- 2. DTM（仅当本次重新跑过 6.1 的 dtm 导入时才执行下面两条）：
--    若本次没动 dtm.tif，把这一段注释掉，dtm_active_table 保持原值
-- DROP TABLE IF EXISTS public.gis_dtm_proj01_b01_active;
-- ALTER TABLE public.gis_dtm_proj01_b01_staging RENAME TO gis_dtm_proj01_b01_active;

-- 3. 更新块配置（dtm_active_table 没切时保留原值）
INSERT INTO public.tilt_block(
  project_code, block_code, footprint, active_period, active_table, dtm_active_table
)
VALUES (
  'proj01', 'b01',
  ST_GeomFromText(
    'POLYGON((<xmin> <ymin>,<xmax> <ymin>,<xmax> <ymax>,<xmin> <ymax>,<xmin> <ymin>))',
    4326
  ),
  to_char(now(), 'YYYYMM'),
  'public.gis_dsm_proj01_b01_active',
  'public.gis_dtm_proj01_b01_active'   -- 若本次没切 DTM，改成 (SELECT dtm_active_table FROM public.tilt_block WHERE project_code='proj01' AND block_code='b01')
)
ON CONFLICT (project_code, block_code) DO UPDATE
  SET active_period    = EXCLUDED.active_period,
      active_table     = EXCLUDED.active_table,
      dtm_active_table = EXCLUDED.dtm_active_table,
      footprint        = EXCLUDED.footprint,
      updated_at       = now();

COMMIT;
~~~

回滚方式：见 9.2。

## 7. 高程采样：统一选源函数

**不再新建 `uav_dsm_height()`**。底层采样函数复用现有的 `gis_dem_elevation_base`：

~~~sql
public.gis_dem_elevation_base(p_geom geometry, p_dem_table text)
~~~

### 7.1 高程数据源的选择规则

1. **区块内（已飞过的块）**：用精细 DTM（`gis_dtm_<project>_<block>_active`），厘米级精度
2. **区块外 或 块内 DTM 是 NoData**：兜底走全省粗 DEM（`public.gis_dem_henan`），米级精度
3. **不物理覆盖 `gis_dem_henan`**：全省底图保持不变，飞行区块的精细高程独立存表

### 7.2 新增统一选源函数 `gis_ground_z()`

调用方永远只调这一个函数，不用关心"这个点在不在飞行块内"：

~~~sql
-- 函数：gis_ground_z
-- 作用：统一地面高程入口。点在飞行块内走精细 DTM，块外/NoData 兜底走全省 gis_dem_henan
-- 参数：p_geom 采样点几何（EPSG:4326）
-- 返回：地面高程 Z
CREATE OR REPLACE FUNCTION public.gis_ground_z(p_geom geometry)
RETURNS double precision
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_dtm_table text;
  v_z double precision;
BEGIN
  -- 1. 查点落在哪个块内（footprint 是 polygon 走 GiST 索引；此处不是栅格，与"rast && 点"不同，无需移除 ST_Intersects）
  SELECT b.dtm_active_table INTO v_dtm_table
  FROM public.tilt_block b
  WHERE b.dtm_active_table IS NOT NULL
    AND ST_Intersects(b.footprint, p_geom)
  LIMIT 1;

  -- 2. 块内：用精细 DTM
  IF v_dtm_table IS NOT NULL THEN
    v_z := public.gis_dem_elevation_base(p_geom, v_dtm_table);
    IF v_z IS NOT NULL THEN
      RETURN v_z;
    END IF;
    -- 块内 dtm 是 NoData（水面/阴影）→ 继续兜底全省 DEM
  END IF;

  -- 3. 块外 或 块内 NoData → 全省 DEM
  RETURN public.gis_dem_elevation_base(p_geom, 'public.gis_dem_henan');
END;
$$;

COMMENT ON FUNCTION public.gis_ground_z IS '统一地面高程入口：块内走精细 DTM，块外/NoData 兜底走全省 gis_dem_henan';
~~~

### 7.3 建筑相对高度

~~~sql
SELECT
  public.gis_dem_elevation_base(p_geom, active_table) AS dsm_z,
  public.gis_ground_z(p_geom)                          AS ground_z,
  public.gis_dem_elevation_base(p_geom, active_table)
    - public.gis_ground_z(p_geom)                       AS building_height_m
FROM public.tilt_block
WHERE project_code = 'proj01' AND block_code = 'b01';
~~~

### 7.3.1 建筑高度清单（DSM 校准）

按"项目 + 块"一次性拉出所有建筑的**标称高度**和**DSM 反推真实高度**，用于校验矢量数据里 `height` 不准的部分。复用现有 `gis_buildings_<project_id>`、`gis_dem_elevation_base`、`gis_ground_z`，不新建表、不改 `gis_mark_buildings`。

~~~sql
-- 函数：gis_building_height_report
-- 作用：输出指定块内所有建筑的标称/校准高度清单
-- 参数：
--   p_project_id   : 对应 gis_buildings_<project_id> 的项目ID
--   p_project_code : 项目缩写，如 proj01，用于查 tilt_block 取 active_table 和 footprint
--   p_block_code   : 块编号，如 b01
-- 返回：building_id / height_nominal（矢量标称） / height_real（DSM屋顶Z - 地面Z）
-- 实现思路：
--   1) 从 tilt_block 取 active_table（DSM）和 footprint
--   2) 用 ST_Clip 把 DSM 裁到建筑面内，ST_SummaryStats 取 max 当屋顶Z
--   3) 建筑面中心点调 gis_ground_z 取地面Z，两者相减得真实高度
CREATE OR REPLACE FUNCTION public.gis_building_height_report(
  p_project_id text,
  p_project_code text,
  p_block_code text
) RETURNS TABLE (
  building_id    text,
  height_numeric numeric,
  height_real    real
)
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_building_table text;
  v_dsm_table      text;
  v_footprint      geometry;
BEGIN
  -- 1. 拼出项目建筑表名 + 取块的 DSM 表和外廓
  v_building_table := 'gis_buildings_' || p_project_id;

  SELECT b.active_table, b.footprint
    INTO v_dsm_table, v_footprint
  FROM public.tilt_block b
  WHERE b.project_code = p_project_code
    AND b.block_code   = p_block_code;

  IF v_dsm_table IS NULL THEN
    RAISE EXCEPTION '块未配置：%/%', p_project_code, p_block_code;
  END IF;

  -- 2. 逐建筑输出：用 DSM 与建筑面的交集 max 当屋顶Z，中心点 gis_ground_z 当地面Z
  RETURN QUERY EXECUTE format($sql$
    SELECT
      b.id::text,
      b.height::numeric,
      (
        COALESCE(
          (SELECT (ST_SummaryStats(ST_Clip(r.rast, 1, b.geom, true))).max
           FROM %s r
           WHERE r.rast && b.geom
          ),
          public.gis_dem_elevation_base(ST_Centroid(b.geom), %L)
        )
        - public.gis_ground_z(ST_Centroid(b.geom))
      )::real AS height_real
    FROM %s b
    WHERE b.geom && %L
    ORDER BY height_real DESC NULLS LAST
    $sql$, v_dsm_table, v_dsm_table, v_building_table, v_footprint);
END;
$$;

COMMENT ON FUNCTION public.gis_building_height_report IS
  '按块输出建筑标称高度和DSM校准真实高度（DSM屋顶Z - 地面Z）';

-- 调用示例：
-- SELECT * FROM public.gis_building_height_report('<project_id>', 'proj01', 'b01');
~~~

### 7.4 速查：什么时候用哪个源

1. **还没飞过的区块**：自动走全省 DEM（无需手动判断）
2. **已飞过的区块内**：自动走精细 DTM（无需手动判断）
3. **已飞过的区块内 DSM**：用 `gis_dem_elevation_base(geom, active_table)` 取当前生效 DSM
4. **想知道某点的最终地面高程**：直接调 `gis_ground_z(geom)`，自动选源

## 8. 网格生成：复用 `gis_grid_nodes_<project_id>`

现有三维网格表已经存在，本期倾斜只负责**写入 DSM 阻塞位**，不再新建 `grid_cell`、`cost_layer`、`obstacle` 这些表。

阻塞位约定：

1. **`block_mask & 1`**
   - 位：`block_mask & 1`
   - 含义：电子围栏
   - 由谁写入：`3.2电子围栏打标记.sql`
2. **`block_mask & 2`**
   - 位：`block_mask & 2`
   - 含义：建筑
   - 由谁写入：`4.2建筑标记.sql` 的 `gis_mark_buildings`
3. **`block_mask & 4`**
   - 位：`block_mask & 4`
   - 含义：**DSM 障碍（本期新增）**
   - 由谁写入：本节新增的 `gis_mark_dsm_obstacle`
4. **`block_mask & 8`**
   - 位：`block_mask & 8`
   - 含义：临时/人工标记
   - 由谁写入：预留

新增一个最小函数，按"块 + clearance"把 DSM 命中的体素写到 `block_mask & 4`：

~~~sql
-- 函数：gis_mark_dsm_obstacle
-- 作用：把项目网格表中，位于指定块当前生效 DSM 下方（含 clearance）的体素标记为 DSM 障碍
-- 参数：
--   p_project_id   : 对应 gis_grid_nodes_<project_id> 的 project_id，用于定位网格表
--   p_project_code : 项目缩写，如 proj01，用于查 tilt_block
--   p_block_code   : 块编号，如 b01
--   p_clearance    : 飞行净空（米），默认 15；网格点 z <= dsm_z + clearance 即视为障碍
-- 返回：code=200 成功，400 块未配置；msg 为描述信息
-- 实现思路（伪 SQL，落地时按项目网格表字段调整）：
--   1) 从 public.tilt_block 取 active_table
--   2) 先清旧 block_mask & ~4
--   3) ST_Value 采样该点 DSM 高程，命中则 block_mask | 4
--   4) 旧期次切换时，先清后写，保证不残留
CREATE OR REPLACE FUNCTION public.gis_mark_dsm_obstacle(
  p_project_id text,
  p_project_code text,
  p_block_code text,
  p_clearance double precision DEFAULT 15
)
RETURNS TABLE (code integer, msg text)
LANGUAGE plpgsql AS $$
DECLARE
  v_dsm_table text;
  v_grid_table text;
  v_footprint geometry;
BEGIN
  -- 1. 取当前生效 DSM 表和块范围（footprint 用于把清/写限定到本块）
  SELECT active_table, footprint INTO v_dsm_table, v_footprint
  FROM public.tilt_block
  WHERE project_code = p_project_code AND block_code = p_block_code;

  IF v_dsm_table IS NULL THEN
    RETURN QUERY SELECT 400, format('块未配置：%s/%s', p_project_code, p_block_code);
    RETURN;
  END IF;

  v_grid_table := format('gis_grid_nodes_%s', p_project_id);

  -- 2. 只清本块范围内的旧 DSM 阻塞位（不能整表清，否则其他块的 &4 会被抹掉）
  EXECUTE format(
    'UPDATE %s n SET block_mask = block_mask & ~4
     WHERE n.block_mask & 4 = 4
       AND n.geom && %L',
    v_grid_table, v_footprint
  );

  -- 3. 采样当前 DSM，命中则置 block_mask & 4
  --    gis_dem_elevation_base 直接返回高程数值（不是 geometry），不要再套 ST_Z
  EXECUTE format($sql$
    UPDATE %s n
    SET block_mask = n.block_mask | 4
    WHERE (n.block_mask & 4) = 0
      AND n.geom && %L
      AND public.gis_dem_elevation_base(n.geom, %L) IS NOT NULL
      AND public.gis_dem_elevation_base(n.geom, %L) >= n.z - %s
    $sql$, v_grid_table, v_footprint, v_dsm_table, v_dsm_table, p_clearance
  );

  RETURN QUERY SELECT 200, format('DSM 障碍已写入 %s，clearance=%s', v_grid_table, p_clearance);
END;
$$;

-- 函数注释
COMMENT ON FUNCTION public.gis_mark_dsm_obstacle IS '按块当前生效 DSM 表，把下方体素标记为 DSM 障碍（block_mask & 4）';
~~~

路径经过的体素是否显示为蓝色，由前端读取 `gis_grid_nodes_<project_id>` 时按"路径覆盖范围"过滤即可，不需要专门往表里写 `display_class = 'BLUE'`。

### 8.1 给 Cesium 的网格接口

后端必须按视域返回网格，不返回整张表：

~~~sql
SELECT x, y, z, geom, block_mask
FROM gis_grid_nodes_<project_id>
WHERE geom && ST_MakeEnvelope($3, $4, $5, $6, 4326)
  AND (block_mask & 7) > 0        -- 只返回带障碍位的体素：围栏 / 建筑 / DSM
LIMIT $7;
~~~

建议返回字段（前端按位着色）：

~~~json
{
  "project": "proj01",
  "gridTable": "gis_grid_nodes_proj01",
  "blocks": [
    {"block": "b01", "period": "202612", "table": "public.gis_dsm_proj01_b01_active"}
  ],
  "cells": [
    {"x": <x>, "y": <y>, "z": 60, "block_mask": 4},
    {"x": <x+step>, "y": <y>, "z": 60, "block_mask": 6}
  ]
}
~~~

前端按 `block_mask` 位着色（位定义见上表）：`&1` 围栏、`&2` 建筑、`&4` DSM 障碍、路径点按轨迹另绘。

## 9. 自动入库与展示流程

**触发时机**：无人机飞回来 → WebODM 处理成倾斜成果（DSM / 点云 / 3D Tiles）→ 自动触发本流程。不是定期重飞。

### 9.1 一次自动入库的标准动作

~~~text
1. WebODM 任务完成回调（或后端轮询到 SUCCESS 状态）
2. 下载新一期 dsm.tif 和 dtm.tif
3. 按本次覆盖的块清单循环执行：每块先 DROP 旧 staging → raster2pgsql 写入新 staging
4. 对每块分别验证切片数和范围（任一失败则 DROP 该块 staging 并告警，不影响其他块）
5. 对每块依次执行 6.2 切换事务（每块独立事务，单块失败不回滚其他块）
6. 对每块依次调用 gis_mark_dsm_obstacle(project_id, project_code, block_code) 重写 block_mask & 4
7. 后端自动调用 gis_astar_3d_flight_plan* 重新出路径
8. 后端通过 WebSocket 广播 tilt:block.swap 事件（含 project_code、block_code、active_period），
   前端收到后重新调用 /api/grid?project=xxx 拉取 Cesium 网格和航线
~~~

### 9.2 回滚

双表模式不保留历史期次，回滚 = 重新跑一次上一期的入库流程：

~~~text
1. 从文件系统（或对象存储）取回上一期 dsm.tif
2. 重新执行 6.1 导入到 staging
3. 重新执行 6.2 切换事务
4. 重跑 gis_mark_dsm_obstacle 和路径规划
~~~

### 9.3 只飞了一小块怎么办

1. **只覆盖一块**：只对这块执行 staging 导入和切换，其它块的 active 表不动
2. **新飞了一块没飞过的块**：`INSERT INTO tilt_block` 新行，正常走 6.1 / 6.2，首次没有旧 active 可 DROP
3. **staging 验证不通过**：直接 DROP staging，active 表保持不动，业务不中断

## 10. PG 验收顺序

~~~text
1. postgis / postgis_raster 扩展已启用
2. 新一期 DSM Raster SRID、分辨率、范围和高程检查通过
3. public.tilt_block 已有该块记录，active_table 指向新一期
4. gis_ground_z(geom) 在块内/块外/NoData 三种场景都能返回正确高程
5. gis_mark_dsm_obstacle() 能把 block_mask & 4 写入 gis_grid_nodes_<project_id>
6. gis_astar_3d_flight_plan() 能基于新 block_mask 返回路径
7. 切换期次后旧 block_mask & 4 已被清理，不会残留
8. 接口按 bbox 只返回带障碍位的体素
9. Cesium 能加载模型、障碍网格和路径
10. staging 失败时 active 表保持不动，业务不中断
~~~

## 11. 更新全省 gis_dem_henan 的方案

> 这是**反向方案**：把每次飞行得到的精细 DTM 物理回写到全省粗底图 `gis_dem_henan` 对应范围。
> 与第 7 节"叠加查询"方案**二选一**，不要同时启用。

### 11.1 与叠加查询方案的取舍

1. **叠加查询（第 7 节已实现）**
   - 优点：不污染全省 DEM，回滚零成本
   - 缺点：调用方需切到 `gis_ground_z()` 才享受到精细数据
2. **物理覆盖（本节）**
   - 优点：现有所有读 `gis_dem_henan` 的函数无需改动，自动生效
   - 缺点：**不可逆**，更新前必须备份被覆盖范围；不同分辨率需要重采样
   - **互斥提示**：若同时启用了第 7 节的 `gis_ground_z()`，调用方会优先走精细 DTM 表，物理覆盖不会被读到（详见 11.6 第 4 条）

### 11.2 更新思路

1. 全省底图 `gis_dem_henan` 是 **EPSG:32650**，飞行产出的 `dtm.tif` 是 **EPSG:4326**
2. 更新前必须先把 DTM 投影重采样到 32650（用 `ST_Transform`）
3. 用 `ST_SetValues` 把目标范围内的像元**直接覆盖**成新 DTM 的值
4. 一个事务里完成：备份 → 覆盖 → 校验，失败回滚

### 11.3 统一更新函数 `gis_dem_patch_update()`

~~~sql
-- 函数：gis_dem_patch_update
-- 作用：把 tilt_block 中指定块的精细 DTM，物理覆盖回全省底图 gis_dem_henan
-- 参数：
--   p_project_code : 项目缩写，如 proj01
--   p_block_code   : 块编号，如 b01
--   p_buffer_m    : 缓冲距离（米），默认 0；扩大一点防止边界突变
--   p_do_backup    : 是否先备份被覆盖范围的旧 DEM，默认 true
-- 返回：code=200 成功；msg 描述信息
-- 注意：
--   1. dtm_active_table 必须已存在且已验证
--   2. 函数内部自动把 DTM 从 4326 投影到 gis_dem_henan 的 32650
--   3. 分辨率不同时按目标栅格重采样（最近邻）
CREATE OR REPLACE FUNCTION public.gis_dem_patch_update(
  p_project_code text,
  p_block_code text,
  p_buffer_m double precision DEFAULT 0,
  p_do_backup boolean DEFAULT true
)
RETURNS TABLE (code integer, msg text)
LANGUAGE plpgsql AS $$
DECLARE
  v_dtm_table      text;
  v_footprint       geometry;
  v_patch_geom      geometry;     -- 加缓冲 + 32650 投影后的范围
  v_henan_srid      integer;
  v_dtm_rast        raster;       -- 投影到 32650 后的 DTM
  v_backup_table    text;
  v_affected_rows   integer;
BEGIN
  -- 1. 取块的 dtm_active_table 和 footprint
  SELECT b.dtm_active_table, b.footprint INTO v_dtm_table, v_footprint
  FROM public.tilt_block b
  WHERE b.project_code = p_project_code
    AND b.block_code   = p_block_code;

  IF v_dtm_table IS NULL THEN
    RETURN QUERY SELECT 400, format('块未配置 DTM：%s/%s', p_project_code, p_block_code);
    RETURN;
  END IF;

  -- 2. 取 gis_dem_henan 的 SRID（应是 32650）
  SELECT ST_SRID(rast) INTO v_henan_srid
  FROM public.gis_dem_henan
  LIMIT 1;

  -- 3. footprint 加缓冲（米）并投影到 henan 的 SRID
  v_patch_geom := ST_Transform(
    ST_Buffer(v_footprint::geography, p_buffer_m)::geometry,
    v_henan_srid
  );

  -- 4. 可选：备份被覆盖范围的旧 DEM 到临时表
  IF p_do_backup THEN
    v_backup_table := format('gis_dem_henan_bak_%s_%s_%s',
                             p_project_code, p_block_code, to_char(now(), 'YYYYMMDDHH24MISS'));
    EXECUTE format(
      'CREATE TABLE public.%I AS
       SELECT rid, rast FROM public.gis_dem_henan
       WHERE ST_Intersects(rast, %L)', v_backup_table, v_patch_geom
    );
  END IF;

  -- 5. 把该块 DTM 投影到 henan 的 SRID，合并成一张单栅格
  --    dtm 表名是动态的，必须用 EXECUTE
  EXECUTE format(
    'SELECT ST_Union(ST_Transform(r.rast, %s))
       FROM %s r
      WHERE ST_Intersects(r.rast, ST_Transform(%L, ST_SRID(r.rast)))',
    v_henan_srid, v_dtm_table, v_patch_geom
  ) INTO v_dtm_rast;

  IF v_dtm_rast IS NULL THEN
    RETURN QUERY SELECT 500, 'DTM 投影合并失败，未更新';
    RETURN;
  END IF;

  -- 6. 逐切片覆盖：把 v_dtm_rast 重采样到每个 henan 切片的分辨率，再用 ST_MapAlgebra 取两者交集的新值
  --    （不能用 ST_SetValues(..., ST_Value(...)) 的旧写法，那个不是合法的 PostGIS Raster API）
  WITH target AS (
    SELECT rid, rast FROM public.gis_dem_henan
    WHERE ST_Intersects(rast, v_patch_geom)
  )
  UPDATE public.gis_dem_henan h
  SET rast = ST_MapAlgebra(
               h.rast,
               1,
               ST_Resample(v_dtm_rast, h.rast, 'NearestNeighbor'),
               1,
               'VALUE [ raster1.val ] NULL',
               'UNION',
               '[rast]'
             )
  FROM target t
  WHERE h.rid = t.rid;
  GET DIAGNOSTICS v_affected_rows = ROW_COUNT;

  -- 7. 刷新所有切片的空间统计
  ANALYZE public.gis_dem_henan;

  RETURN QUERY SELECT 200, format(
    '已用 %s 覆盖 gis_dem_henan 范围 %s（%s 行切片）；备份表 %s',
    v_dtm_table, v_patch_geom::text, v_affected_rows,
    COALESCE(v_backup_table, '无')
  );
END;
$$;

COMMENT ON FUNCTION public.gis_dem_patch_update IS
  '把飞行块的精细 DTM 物理回写到全省 gis_dem_henan；调用前请确认业务已切换或叠加查询已停用';
~~~

### 11.4 调用方式

~~~sql
-- 标准用法：更新 b01 块的精细 DTM 到全省底图，自动备份
SELECT * FROM public.gis_dem_patch_update('proj01', 'b01', 5, true);
-- 返回 code=200，msg 里包含被覆盖行数和备份表名
~~~

### 11.5 回滚（覆盖后悔了）

~~~sql
-- 1. 用备份表还原（假设刚才返回的备份表名是 gis_dem_henan_bak_proj01_b01_20261211153000）
BEGIN;

-- 2. 删除当前范围里已被覆盖的切片
DELETE FROM public.gis_dem_henan
WHERE ST_Intersects(rast, ST_Transform(
        (SELECT footprint FROM public.tilt_block
         WHERE project_code='proj01' AND block_code='b01'),
        ST_SRID(rast)
      ));

-- 3. 从备份表插回
INSERT INTO public.gis_dem_henan(rid, rast)
SELECT rid, rast FROM public.gis_dem_henan_bak_proj01_b01_20261211153000;

COMMIT;

-- 4. 确认无误后删除备份表
DROP TABLE public.gis_dem_henan_bak_proj01_b01_20261211153000;
~~~

### 11.6 风险与注意事项

1. **不可逆**：覆盖后全省底图就变了，所有下游业务读到的都是新精细数据
2. **分辨率差异**：DTM 通常 5~10cm，henan 通常 30m，覆盖时按目标表分辨率重采样
3. **边界突变**：覆盖范围边缘的高程会从"精细"突然跳到"粗 DEM"，所以建议用 `p_buffer_m=5` 做缓冲带
4. **与叠加查询方案互斥**：如果还启用了第 7 节的 `gis_ground_z()`，调用方会优先走精细 DTM 表，物理覆盖不会被读到
5. **大切片 IO**：覆盖范围越大，`ST_MapAlgebra` 越慢；建议每次只覆盖一小块
