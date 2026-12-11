# PG 操作文件：倾斜摄影障碍网格和路径数据

本文件负责把 WebODM 产出的 DSM、点云和模型元数据写入现有 PostgreSQL/PostGIS 库 `ktd_lx_2026gis`，生成三维红色障碍网格、橙色代价区域和蓝色可行路径数据。

**核心原则**：不另起 `uav` schema，不新建整套成果归档表，只在现有体系里新增"项目块 + 期次"两个维度。

## 目录

- [1. 最终目的和实现效果](#1-最终目的和实现效果)
- [2. 前置数据](#2-前置数据)
- [3. 与当前工程的对应关系](#3-与当前工程的对应关系)
- [4. 库和扩展（复用现有）](#4-库和扩展复用现有)
- [5. 分块 + 期次命名规则](#5-分块--期次命名规则)
- [6. DSM 导入](#6-dsm-导入)
  - [6.1 raster2pgsql](#61-raster2pgsql照搬-6demmd-流程)
  - [6.2 块配置登记](#62-块配置登记)
- [7. 高程采样：复用现有 DEM 函数](#7-高程采样复用现有-dem-函数)
- [8. 网格生成：复用 gis_grid_nodes_<project_id>](#8-网格生成复用-gis_grid_nodes_project_id)
  - [8.1 给 Cesium 的网格接口](#81-给-cesium-的网格接口)
- [9. 定期飞行的更新流程](#9-定期飞行的更新流程)
  - [9.1 一次重飞的标准动作](#91-一次重飞的标准动作)
  - [9.2 回滚](#92-回滚)
  - [9.3 只飞了一小块怎么办](#93-只飞了一小块怎么办)
- [10. PG 验收顺序](#10-pg-验收顺序)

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
5. **定期更新**
   - 环节：定期更新
   - 效果：每季度重飞后只需导入新一期 DSM、切换 `tilt_block.active_table`、重跑一次 `gis_mark_dsm_obstacle`，网格和路径即自动刷新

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
   - 要求：**可省**
   - 用途：**复用现有 `public.gis_dem_henan`**（全省地面高程），不单独导入；建筑相对高度 = DSM − DEM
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
   - 说明：全省 DTM/地面高程栅格（EPSG:4326）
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

本次倾斜摄影只需新增：**每块每期一张 DSM 栅格表** 和 **DSM 写入 `block_mask & 4` 的小函数**。其余路径规划、电子围栏、建筑打标函数全部沿用。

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

## 5. 分块 + 期次命名规则

一次航飞通常只覆盖项目的一小块，且会定期重飞，因此每张 DSM 表用三要素命名：

~~~text
gis_dsm_<project>_<block>_<period>
~~~

1. **`<project>`**
   - 要素：`<project>`
   - 示例：`lc`（聊城）
   - 说明：项目缩写，小写英文
2. **`<block>`**
   - 要素：`<block>`
   - 示例：`b01`
   - 说明：项目内的块编号，一次航飞可能只覆盖 `b01`、`b02` 中的一块
3. **`<period>`**
   - 要素：`<period>`
   - 示例：`202612`
   - 说明：航飞期次，年月，用于定期更新

示例表名：

1. **`public.gis_dsm_lc_b01_202612`**
   - 表名：`public.gis_dsm_lc_b01_202612`
   - 含义：聊城 b01 块，2026 年 12 月这期 DSM
2. **`public.gis_dsm_lc_b01_202703`**
   - 表名：`public.gis_dsm_lc_b01_202703`
   - 含义：同一 b01 块，2027 年 3 月重飞的一期
3. **`public.gis_dsm_lc_b02_202612`**
   - 表名：`public.gis_dsm_lc_b02_202612`
   - 含义：相邻 b02 块，同一期次

**块的外廓**（footprint）用一张配置表登记，用来在新一期导入后判断要不要重刷网格：

~~~sql
-- 倾斜项目块配置：新增一张即可，规模小，不另起 schema
CREATE TABLE IF NOT EXISTS public.tilt_block (
  id bigserial PRIMARY KEY,
  project_code text NOT NULL,
  block_code text NOT NULL,
  footprint geometry(Polygon, 4326) NOT NULL,
  active_period text NOT NULL,        -- 当前生效期次，例如 '202612'
  active_table  text NOT NULL,        -- 当前生效 DSM 表名，例如 'public.gis_dsm_lc_b01_202612'
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (project_code, block_code)
);
CREATE INDEX IF NOT EXISTS idx_tilt_block_geom ON public.tilt_block USING gist (footprint);
~~~

## 6. DSM 导入

### 6.1 raster2pgsql（照搬 6.DEM.md 流程）

普通 PowerShell 窗口执行（不要在 PS5 里直接 `>` 重定向）：

~~~powershell
# 第 1 步：生成 SQL（注意 -s 必须写 dsm.tif 自身的真实 SRID，先用 gdalinfo 确认）
cmd /c "raster2pgsql -s 4326 -I -C -M -t 256x256 ""D:\tilt\lc\b01\202612\dsm.tif"" public.gis_dsm_lc_b01_202612 > D:\tilt\lc\b01\202612\gis_dsm_lc_b01_202612.sql"

# 第 2 步：导入
cmd /c "set PGPASSWORD=Ktd@postSQL@2026!@#&& psql -h 192.168.110.6 -p 5432 -U zhuoyi -d ktd_lx_2026gis -f D:\tilt\lc\b01\202612\gis_dsm_lc_b01_202612.sql"

# 第 3 步：验证切片数
cmd /c "set PGPASSWORD=Ktd@postSQL@2026!@#&& psql -h 192.168.110.6 -p 5432 -U zhuoyi -d ktd_lx_2026gis -c ""SELECT COUNT(*) FROM public.gis_dsm_lc_b01_202612;"""
~~~

必须确认 SRID、像元大小、NoData 和范围；坐标错误时重新生成 Raster，不要只修改数据库 SRID 标签。

### 6.2 块配置登记

~~~sql
INSERT INTO public.tilt_block(project_code, block_code, footprint, active_period, active_table)
VALUES (
  'lc', 'b01',
  ST_GeomFromText(
    'POLYGON((115.40 36.40,115.50 36.40,115.50 36.50,115.40 36.50,115.40 36.40))',
    4326
  ),
  '202612',
  'public.gis_dsm_lc_b01_202612'
)
ON CONFLICT (project_code, block_code) DO UPDATE
  SET active_period = EXCLUDED.active_period,
      active_table  = EXCLUDED.active_table,
      footprint    = EXCLUDED.footprint,
      updated_at   = now();
~~~

## 7. 高程采样：复用现有 DEM 函数

**不再新建 `uav_dsm_height()`**。统一入口就是现有函数：

~~~sql
public.gis_dem_elevation_base(p_geom geometry, p_dem_table text)
~~~

- 取 DSM 高程：`gis_dem_elevation_base(geom, 'public.gis_dsm_lc_b01_202612')`
- 取地面高程：`gis_dem_elevation_base(geom, 'public.gis_dem_henan')`
- 建筑相对高度：两者 Z 值相减即可

项目里"按块找当前生效 DSM 表"的辅助查询：

~~~sql
SELECT active_table
FROM public.tilt_block
WHERE project_code = 'lc'
  AND block_code = 'b01';
~~~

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
--   p_project_id  : 对应 gis_grid_nodes_<project_id> 的 project_id
--   p_block_code : 块编号
--   p_clearance  : 飞行净空（米），默认 15
-- 实现思路（伪 SQL，落地时按项目网格表字段调整）：
--   1) 从 public.tilt_block 取 active_table
--   2) ST_Value 采样该点 DSM 高程
--   3) 网格点 z <= dsm_z + p_clearance 时，block_mask = block_mask | 4
--   4) 旧期次切换时，先 block_mask = block_mask & ~4 再重写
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
BEGIN
  -- 1. 取当前生效 DSM 表
  SELECT active_table INTO v_dsm_table
  FROM public.tilt_block
  WHERE project_code = p_project_code AND block_code = p_block_code;

  IF v_dsm_table IS NULL THEN
    RETURN QUERY SELECT 400, format('块未配置：%s/%s', p_project_code, p_block_code);
    RETURN;
  END IF;

  v_grid_table := format('gis_grid_nodes_%s', p_project_id);

  -- 2. 先清掉旧的 DSM 阻塞位
  EXECUTE format(
    'UPDATE %s SET block_mask = block_mask & ~4 WHERE block_mask & 4 = 4',
    v_grid_table
  );

  -- 3. 采样当前 DSM，命中则置 block_mask & 4
  --    （利用现有 gis_dem_elevation_base，把网格点 geometry 转 4326 后取 Z，与点 z 比较）
  EXECUTE format($sql$
    UPDATE %s n
    SET block_mask = n.block_mask | 4
    WHERE (n.block_mask & 4) = 0
      AND public.gis_dem_elevation_base(n.geom, %L) IS NOT NULL
      AND ST_Z(public.gis_dem_elevation_base(n.geom, %L)) >= n.z - %s
    $sql$, v_grid_table, v_dsm_table, v_dsm_table, p_clearance
  );

  RETURN QUERY SELECT 200, format('DSM 障碍已写入 %s，clearance=%s', v_grid_table, p_clearance);
END;
$$;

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
  "project": "lc",
  "gridTable": "gis_grid_nodes_lc",
  "blocks": [
    {"block": "b01", "period": "202612", "table": "public.gis_dsm_lc_b01_202612"}
  ],
  "cells": [
    {"x": 115.41, "y": 36.41, "z": 60, "block_mask": 4},
    {"x": 115.42, "y": 36.41, "z": 60, "block_mask": 6}
  ]
}
~~~

前端按 `block_mask` 位着色：`&1` 围栏、`&2` 建筑、`&4` DSM 障碍、路径点按轨迹另绘。

## 9. 定期飞行的更新流程

定期重飞不是替换整张全国 DEM，而是"**同一批块** → 新一期表"的滚动更新。

### 9.1 一次重飞的标准动作

~~~text
1. 新成果下载：见 WebODM操作.md 第 6 节
2. 生成新表：raster2pgsql 到 public.gis_dsm_<project>_<block>_<YYYYMM>
3. 验证切片数和范围
4. UPDATE public.tilt_block SET active_period / active_table 指向新表（事务里完成）
5. 调用 gis_mark_dsm_obstacle(...) 重写 block_mask & 4
6. 后端调用 gis_astar_3d_flight_plan* 重新出路径
7. 旧期次表保留 1~2 个周期，用于回滚和对比
~~~

### 9.2 回滚

~~~sql
-- 把块指回上一期
UPDATE public.tilt_block
SET active_period = '202609',
    active_table  = 'public.gis_dsm_lc_b01_202609'
WHERE project_code = 'lc' AND block_code = 'b01';

-- 重跑阻塞位
SELECT * FROM public.gis_mark_dsm_obstacle('lc', 'lc', 'b01', 15);
~~~

### 9.3 只飞了一小块怎么办

- **只覆盖一块**：只更新这块 `tilt_block` 的 `active_table`，其它块不动，其它块的 `block_mask & 4` 保留
- **新飞了一块没飞过的块**：`INSERT INTO tilt_block` 新行，正常走 6.1 / 6.2
- **新一期范围小于旧一期**：以新一期 footprint 为准；旧一期覆盖但新一期没覆盖的体素，由第 8 节函数里"先清 `& 4` 再重写"保证不会残留

## 10. PG 验收顺序

~~~text
1. postgis / postgis_raster 扩展已启用
2. 新一期 DSM Raster SRID、分辨率、范围和高程检查通过
3. public.tilt_block 已有该块记录，active_table 指向新一期
4. gis_dem_elevation_base(geom, active_table) 能返回采样高程
5. gis_mark_dsm_obstacle() 能把 block_mask & 4 写入 gis_grid_nodes_<project_id>
6. gis_astar_3d_flight_plan() 能基于新 block_mask 返回路径
7. 切换期次后旧 block_mask & 4 已被清理，不会残留
8. 接口按 bbox 只返回带障碍位的体素
9. Cesium 能加载模型、障碍网格和路径
10. 旧期次表回滚验证通过
~~~
