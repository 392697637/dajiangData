# PG 操作文件：倾斜摄影障碍网格和路径数据

本文件负责把 WebODM 产出的 DSM、点云和模型元数据写入 PostgreSQL/PostGIS，并生成图片中类似的三维红色障碍网格、橙色代价区域和蓝色可行路径数据。

## 0. 前置数据

WebODM 下载和成果归档见 [WebODM操作.md](./WebODM操作.md) 第 6 节。本文件从成果已经完成检查、可以进入 PostgreSQL/PostGIS 开始。

开始 PG 操作前需要准备：

| 数据 | 要求 | 用途 |
| --- | --- | --- |
| `dsm.tif` | **必须** | 导入 Raster，生成障碍网格 |
| `dtm.tif` | 建议 | 计算地面高程和建筑相对高度 |
| 点云 `.las` 或 `.laz` | 建议 | 核验高程和补查细小障碍 |
| WebODM 任务参数和质量报告 | **必须留档** | 记录成果版本和质量检查结果 |
| 规划坐标系和垂直基准 | **必须确认** | 统一 Raster、网格、路径和 Cesium 高程 |

3D Tiles 文件只由前后端使用，发布方式见 [前后端操作.md](./前后端操作.md) 第 3 节。PG 计算的核心输入是 `dsm.tif`，点云和报告用于检查与追溯。

## 1. 与当前工程的对应关系

当前后端 backend/api/path_planning.py 已调用以下数据库函数：

~~~text
gis_generate_3d_grid()
gis_astar_3d_flight_plan()
gis_astar_3d_flight_plan_build()
~~~

当前 POST /api/dji/grid 只触发网格生成并返回摘要，还没有把网格单元返回给 Cesium。因此需要增加网格单元查询接口和显示属性。当前 POST /api/dji/path、POST /api/dji/path/build-fine 可以继续作为第一版路径入口，但生产请求需要增加 planning_version_id。

## 2. 建库和扩展

~~~sql
CREATE DATABASE uav_gis;
\c uav_gis

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS postgis_raster;
CREATE SCHEMA IF NOT EXISTS uav;
~~~

示例统一使用 EPSG:32649，实际项目必须替换为测区真实米制投影。Cesium 返回时转换为 EPSG:4326，高度必须明确是正高、相对高还是椭球高。

## 3. 核心表

### 3.1 项目、区块、航飞和成果

~~~sql
CREATE TABLE uav.project (
  id text PRIMARY KEY,
  name text NOT NULL,
  planning_srid integer NOT NULL,
  vertical_datum text NOT NULL DEFAULT 'UNKNOWN',
  default_clearance_m double precision NOT NULL DEFAULT 15,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE uav.block (
  id bigserial PRIMARY KEY,
  project_id text NOT NULL REFERENCES uav.project(id),
  block_code text NOT NULL,
  geom geometry(Polygon, 32649) NOT NULL,
  active_version_id bigint,
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (project_id, block_code)
);
CREATE INDEX idx_uav_block_geom ON uav.block USING gist (geom);

CREATE TABLE uav.mission (
  id text PRIMARY KEY,
  project_id text NOT NULL REFERENCES uav.project(id),
  block_id bigint REFERENCES uav.block(id),
  captured_at timestamptz,
  footprint geometry(Polygon, 32649),
  source_uri text NOT NULL,
  checksum text,
  status text NOT NULL DEFAULT 'CREATED',
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_uav_mission_footprint ON uav.mission USING gist (footprint);

CREATE TABLE uav.webodm_task (
  id bigserial PRIMARY KEY,
  mission_id text NOT NULL REFERENCES uav.mission(id),
  remote_task_id text NOT NULL UNIQUE,
  status text NOT NULL DEFAULT 'SUBMITTED',
  progress numeric(5,2) NOT NULL DEFAULT 0,
  options jsonb NOT NULL DEFAULT '{}'::jsonb,
  error_message text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE uav.product_version (
  id bigserial PRIMARY KEY,
  mission_id text NOT NULL REFERENCES uav.mission(id),
  block_id bigint REFERENCES uav.block(id),
  product_type text NOT NULL CHECK (product_type IN
                    ('DSM','DTM','POINT_CLOUD','MESH','ORTHO','REPORT')),
  uri text NOT NULL,
  checksum text NOT NULL,
  srid integer,
  resolution_x double precision,
  resolution_y double precision,
  footprint geometry(Polygon, 32649),
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  status text NOT NULL DEFAULT 'CREATED',
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (mission_id, block_id, product_type, checksum)
);
CREATE INDEX idx_uav_product_footprint ON uav.product_version USING gist (footprint);
~~~

### 3.2 DSM 版本和 Raster

~~~sql
CREATE TABLE uav.planning_version (
  id bigserial PRIMARY KEY,
  block_id bigint NOT NULL REFERENCES uav.block(id),
  dsm_product_id bigint NOT NULL REFERENCES uav.product_version(id),
  parameter_hash text NOT NULL,
  grid_xy_m double precision NOT NULL,
  grid_z_m double precision NOT NULL,
  clearance_m double precision NOT NULL,
  status text NOT NULL DEFAULT 'PROCESSING',
  quality_report jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE uav.dsm_tile (
  id bigserial PRIMARY KEY,
  planning_version_id bigint NOT NULL REFERENCES uav.planning_version(id),
  rast raster NOT NULL,
  footprint geometry(Polygon, 32649) NOT NULL,
  checksum text NOT NULL,
  nodata double precision
);
CREATE INDEX idx_uav_dsm_tile_footprint ON uav.dsm_tile USING gist (footprint);
~~~

### 3.3 障碍物、网格、代价和路径

~~~sql
CREATE TABLE uav.obstacle (
  id bigserial PRIMARY KEY,
  planning_version_id bigint NOT NULL REFERENCES uav.planning_version(id),
  obstacle_type text NOT NULL,
  footprint geometry(MultiPolygon, 32649) NOT NULL,
  bottom_h double precision,
  top_h double precision,
  height double precision,
  source_kind text NOT NULL DEFAULT 'DSM',
  review_status text NOT NULL DEFAULT 'PENDING',
  planning_enabled boolean NOT NULL DEFAULT true,
  properties jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX idx_uav_obstacle_geom ON uav.obstacle USING gist (footprint);

CREATE TABLE uav.grid_level (
  level integer PRIMARY KEY,
  cell_xy_m double precision NOT NULL,
  cell_z_m double precision NOT NULL,
  neighbor_mode text NOT NULL DEFAULT '26'
);

CREATE TABLE uav.grid_cell (
  planning_version_id bigint NOT NULL REFERENCES uav.planning_version(id),
  level integer NOT NULL REFERENCES uav.grid_level(level),
  ix integer NOT NULL,
  iy integer NOT NULL,
  iz integer NOT NULL,
  geom geometry(PolygonZ, 32649) NOT NULL,
  blocked boolean NOT NULL DEFAULT false,
  cost double precision NOT NULL DEFAULT 1,
  display_class text NOT NULL DEFAULT 'FREE',
  source_mask integer NOT NULL DEFAULT 0,
  PRIMARY KEY (planning_version_id, level, ix, iy, iz)
);
CREATE INDEX idx_uav_grid_cell_geom ON uav.grid_cell USING gist (geom);

CREATE TABLE uav.cost_layer (
  id bigserial PRIMARY KEY,
  planning_version_id bigint NOT NULL REFERENCES uav.planning_version(id),
  layer_type text NOT NULL,
  geom geometry(Geometry, 32649) NOT NULL,
  z_min double precision,
  z_max double precision,
  cost double precision NOT NULL,
  hard_constraint boolean NOT NULL DEFAULT false,
  properties jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX idx_uav_cost_layer_geom ON uav.cost_layer USING gist (geom);

CREATE TABLE uav.flight_plan (
  id bigserial PRIMARY KEY,
  planning_version_id bigint NOT NULL REFERENCES uav.planning_version(id),
  request_json jsonb NOT NULL,
  raw_path geometry(LineStringZ, 32649),
  smooth_path geometry(LineStringZ, 32649),
  waypoints jsonb NOT NULL,
  validation jsonb NOT NULL DEFAULT '{}'::jsonb,
  status text NOT NULL DEFAULT 'CREATED',
  created_at timestamptz NOT NULL DEFAULT now()
);
~~~

网格颜色约定：RED 表示硬障碍，ORANGE 表示高代价或风险，BLUE 表示最终路径覆盖网格，FREE 默认不显示或半透明显示。

## 4. DSM 导入

### 4.1 raster2pgsql

普通 cmd 执行：

~~~bat
cd C:\Program Files\PostgreSQL\17\bin
raster2pgsql -s 32649 -I -C -M -t 256x256 ^
  D:\uav-projects\project-001\mission-20261120-001\webodm\dsm\dsm.tif ^
  uav.dsm_import ^
  | psql -h 127.0.0.1 -p 5432 -U gis_writer -d uav_gis
~~~

检查 Raster：

~~~sql
SELECT rid, ST_SRID(rast), ST_ScaleX(rast), ST_ScaleY(rast),
       ST_Width(rast), ST_Height(rast), ST_Envelope(rast)
FROM uav.dsm_import
LIMIT 10;
~~~

必须确认 SRID、像元大小、NoData 和范围；坐标错误时重新生成 Raster，不要只修改数据库 SRID 标签。

### 4.2 绑定规划版本

~~~sql
INSERT INTO uav.dsm_tile(planning_version_id, rast, footprint, checksum, nodata)
SELECT 1001, rast, ST_Envelope(rast), 'sha256:dsm-version-001', -9999
FROM uav.dsm_import;
~~~

## 5. Ganos 对标函数

| Ganos 能力 | 本项目函数 | 作用 |
| --- | --- | --- |
| ST_MatchGridLevel | uav_match_grid_level() | 选择与 DSM 匹配的网格级别 |
| ST_As3DGrid | uav_build_grid_from_dsm() | 生成 DSM 障碍体 |
| ST_SetCost | uav_set_cost() | 写入建筑、围栏和临时障碍代价 |
| ST_CostUnion | uav_cost_union() | 合并多源代价，硬障碍优先 |
| ST_3DGridPath | uav_3d_grid_path() | A* / Dijkstra 三维寻路 |

初始化网格级别：

~~~sql
INSERT INTO uav.grid_level(level, cell_xy_m, cell_z_m, neighbor_mode)
VALUES
  (24, 4.0, 4.0, '26'),
  (25, 2.0, 2.0, '26'),
  (26, 1.0, 1.0, '26')
ON CONFLICT (level) DO NOTHING;
~~~

DSM 高程采样函数：

~~~sql
CREATE OR REPLACE FUNCTION uav_dsm_height(
  p_version_id bigint,
  p_x double precision,
  p_y double precision
) RETURNS double precision
LANGUAGE sql STABLE AS $$
  SELECT ST_Value(
    d.rast, 1,
    ST_SetSRID(ST_Point(p_x, p_y), 32649),
    true
  )
  FROM uav.dsm_tile d
  WHERE d.planning_version_id = p_version_id
    AND ST_Intersects(
      d.footprint,
      ST_SetSRID(ST_Point(p_x, p_y), 32649)
    )
  LIMIT 1;
$$;
~~~

设置代价函数：

~~~sql
CREATE OR REPLACE FUNCTION uav_set_cost(
  p_version_id bigint,
  p_layer_type text,
  p_geom geometry,
  p_z_min double precision,
  p_z_max double precision,
  p_cost double precision,
  p_hard boolean
) RETURNS bigint
LANGUAGE plpgsql AS $$
DECLARE
  v_count bigint;
BEGIN
  INSERT INTO uav.cost_layer(
    planning_version_id, layer_type, geom, z_min, z_max,
    cost, hard_constraint
  ) VALUES (
    p_version_id, p_layer_type, ST_Force2D(p_geom), p_z_min, p_z_max,
    p_cost, p_hard
  );

  UPDATE uav.grid_cell c
  SET blocked = c.blocked OR p_hard,
      cost = CASE WHEN p_hard THEN 2147483647
                  ELSE GREATEST(c.cost, p_cost) END,
      display_class = CASE WHEN p_hard THEN 'RED'
                           WHEN p_cost >= 100 THEN 'ORANGE'
                           ELSE c.display_class END,
      source_mask = c.source_mask | 2
  WHERE c.planning_version_id = p_version_id
    AND c.geom && ST_Force3D(p_geom)
    AND ST_Intersects(c.geom, ST_Force3D(p_geom));

  GET DIAGNOSTICS v_count = ROW_COUNT;
  RETURN v_count;
END;
$$;
~~~

## 6. 网格生成和路径关系

网格生成逻辑：

~~~text
根据 bbox 和 level 计算 ix/iy/iz
  → 调用 uav_dsm_height()
  → z <= DSM + clearance 的单元写入 blocked=true
  → NoData 单元写入 blocked=true
  → 建筑/围栏代价层调用 uav_set_cost()
  → 更新 display_class
~~~

当前工程已有 gis_generate_3d_grid、gis_astar_3d_flight_plan、gis_astar_3d_flight_plan_build，迁移时先保持原函数，再增加 planning_version_id、稀疏 grid_cell 和 display_class。路径经过的单元更新为 BLUE。

不要在大范围按 1 m 生成所有自由体素；使用区块、障碍稀疏网格和规划走廊裁剪。

## 7. 给 Cesium 的网格接口

后端必须按视域返回网格，不返回整张表：

~~~sql
SELECT planning_version_id, level, ix, iy, iz,
       ST_XMin(ST_3DExtent(geom)) AS min_x,
       ST_YMin(ST_3DExtent(geom)) AS min_y,
       ST_ZMin(ST_3DExtent(geom)) AS min_z,
       ST_XMax(ST_3DExtent(geom)) AS max_x,
       ST_YMax(ST_3DExtent(geom)) AS max_y,
       ST_ZMax(ST_3DExtent(geom)) AS max_z,
       blocked, cost, display_class
FROM uav.grid_cell
WHERE planning_version_id = $1
  AND level = $2
  AND geom && ST_Transform(ST_MakeEnvelope($3,$4,$5,$6,4326), 32649)
  AND display_class IN ('RED','ORANGE','BLUE')
LIMIT $7;
~~~

建议返回中心点和尺寸，避免传输完整 PolygonZ：

~~~json
{
  "level": 25,
  "cellSize": {"x": 2, "y": 2, "z": 2},
  "cells": [
    {"ix": 100, "iy": 200, "iz": 30, "class": "RED", "cost": 2147483647},
    {"ix": 101, "iy": 200, "iz": 30, "class": "ORANGE", "cost": 200},
    {"ix": 102, "iy": 200, "iz": 30, "class": "BLUE", "cost": 1}
  ]
}
~~~

## 8. PG 验收顺序

~~~text
1. postgis/postgis_raster 扩展成功
2. DSM Raster SRID、分辨率、范围和高程检查通过
3. planning_version、dsm_tile 有记录
4. uav_dsm_height() 能返回采样高程
5. grid_cell 能生成 RED 障碍单元
6. cost_layer 能生成 ORANGE 代价单元
7. gis_astar_3d_flight_plan() 能返回路径
8. 路径覆盖网格更新为 BLUE
9. 网格接口按 bbox 返回数据
10. Cesium 能加载模型、网格和路径
~~~
