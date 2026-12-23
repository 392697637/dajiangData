-- ========================================================================================
-- 倾斜摄影模块 建表脚本
-- ========================================================================================
-- 文件定位：把 PG操作.md 中的倾斜模块建表 DDL 汇总为可直接执行的 SQL 脚本
-- 表清单：
--   1. gis_tilt_product    倾斜项目登记表：每项目一行，记录 active 表名、期次和 footprint（见 PG操作.md 2.2 节）
--   2. gis_tilt_building   建筑成果表：建筑面 + 标称高度 + DSM 校准高度（见 PG操作.md 7.1 节）
-- 注意事项：建表只执行一次，永久复用；重复执行不会报错。
-- ========================================================================================

-- =============================================================================
-- 表名称：gis_tilt_product
-- 表功能：倾斜项目配置登记，每项目一行，记录 active DSM/DTM 表名、期次和项目区外廓 footprint。
-- 写入方式：由函数 gis_tilt_swap(...) 在切换 active 表时自动 INSERT / ON CONFLICT 更新。
-- =============================================================================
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

-- =============================================================================
-- 表名称：gis_tilt_building
-- 表功能：存项目建筑面及其高度，标称高度（矢量）与 DSM 校准高度（真实）都保留。
-- 写入方式：由函数 gis_tilt_building_refresh(p_project_id) 按项目先删后插整体重写。
-- 关联表：gis_buildings_<project_id>（数据来源）、gis_tilt_product（DSM active 表与期次）。
-- =============================================================================
CREATE TABLE IF NOT EXISTS public.gis_tilt_building (
  id bigserial PRIMARY KEY,
  project_id text NOT NULL,                  -- 32位hex项目ID，与 gis_tilt_product.project_id 一致
  active_period text,                        -- 生成时对应的 DSM 期次，用于追溯是哪次飞行算出来的
  building_id text NOT NULL,                 -- 原建筑表主键，整体重写时用于定位
  height_nominal numeric,                    -- 矢量数据里的标称高度，可能为空或不准
  ground_z double precision,                 -- 建筑中心点的地面海拔（区内走 DTM，区外兜底全省 DEM）
  roof_z double precision,                   -- 建筑面范围内 DSM 最大值，即屋顶海拔
  height_real double precision,              -- roof_z - ground_z，DSM 反推的真实高度
  geom geometry(Geometry, 4326) NOT NULL,    -- 建筑面，EPSG:4326
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (project_id, building_id)
);

CREATE INDEX IF NOT EXISTS idx_gis_tilt_building_geom ON public.gis_tilt_building USING gist (geom);
CREATE INDEX IF NOT EXISTS idx_gis_tilt_building_project ON public.gis_tilt_building (project_id);

COMMENT ON TABLE public.gis_tilt_building IS '倾斜建筑成果表：建筑面 + 标称高度 + DSM 校准高度，每项目每次重飞整体重写';
COMMENT ON COLUMN public.gis_tilt_building.id IS '主键';
COMMENT ON COLUMN public.gis_tilt_building.project_id IS '项目ID（32位hex）';
COMMENT ON COLUMN public.gis_tilt_building.active_period IS '生成时对应的 DSM 期次，格式 YYYYMM';
COMMENT ON COLUMN public.gis_tilt_building.building_id IS '原建筑表主键（id 或 gid）';
COMMENT ON COLUMN public.gis_tilt_building.height_nominal IS '矢量标称高度';
COMMENT ON COLUMN public.gis_tilt_building.ground_z IS '建筑中心点地面海拔';
COMMENT ON COLUMN public.gis_tilt_building.roof_z IS '建筑面范围内 DSM 最高值，即屋顶海拔';
COMMENT ON COLUMN public.gis_tilt_building.height_real IS 'DSM 反推真实高度 = roof_z - ground_z';
COMMENT ON COLUMN public.gis_tilt_building.geom IS '建筑面，EPSG:4326';
COMMENT ON COLUMN public.gis_tilt_building.updated_at IS '最近一次重写时间';
