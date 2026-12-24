-- ========================================================================================
-- 倾斜摄影入库模块 函数脚本
-- ========================================================================================
-- 文件定位：把 PG操作.md 中的倾斜模块函数汇总为可直接部署的 SQL 脚本
-- 函数清单（按顺序执行，各自内部先 gis_drop_function 再重建）：
--   1. gis_dem_fix_srid            修复 raster2pgsql 误标 SRID 的 staging 栅格
--   2. gis_tilt_swap               staging 校验通过后切换成 active，并登记 gis_tilt_product
--   3. gis_ground_z                统一地面高程入口：区内走项目 DTM，区外兜底全省 DEM
--   4. gis_building_height_report  建筑高度报表
--   5. gis_tilt_building_refresh   建筑面 + 高度写成果表 gis_tilt_building
--   6. gis_mark_dsm_obstacle       按 DSM 给网格体素打倾斜摄影障碍位 block_mask & 8
--   7. gis_dem_patch_update        把项目 DTM 物理回写全省底图 gis_dem_henan
-- 依赖（不在本文件内）：
--   - gis_dem_elevation_base(p_geom, p_dem_table, p_scale) 见 PGSQL/函数/6DEM/6.1DEM.sql
--   - gis_generate_3d_grid(...)                           见 PGSQL/函数/2电子围栏/3.1粗三维网格生成.sql
--   - 公共表 public.gis_error_log、public.jc_sheng、public.gis_grid_nodes_<project_id>
-- ========================================================================================

-- ========================================================================================
-- 重建函数前清理
-- ========================================================================================
SELECT public.gis_drop_function('gis_dem_fix_srid');

-- =============================================================================
-- 函数名称：gis_dem_fix_srid
-- 函数功能：修复 raster2pgsql 误标 SRID 的 staging 栅格。先判断坐标是否已是 4326（是则跳过转换），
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

-- ========================================================================================
-- 重建函数前清理
-- ========================================================================================
SELECT public.gis_drop_function('gis_tilt_swap');

-- =============================================================================
-- 函数名称：gis_tilt_swap
-- 函数功能：把项目 staging 栅格切换成 active，并自动登记 gis_tilt_product 项目配置。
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
    v_has_dsm_rast_gist BOOLEAN;
    v_has_dtm_rast_gist BOOLEAN;
    v_rast_index_name TEXT;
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
    -- raster2pgsql -I 通常已经创建 rast GiST 索引。这里再次校验 staging，
    -- 缺失时在切换前补建，确保 RENAME 到 active 后单点采样可以走空间索引。
    EXECUTE format($sql$
        SELECT EXISTS (
            SELECT 1
            FROM pg_index i
            WHERE i.indrelid = to_regclass(%L)
              AND i.indisvalid
              AND i.indisready
              AND pg_get_indexdef(i.indexrelid) ILIKE '%%USING gist (rast)%%'
        )
    $sql$, format('%I.%I', current_schema(), v_dsm_staging))
    INTO v_has_dsm_rast_gist;

    IF NOT v_has_dsm_rast_gist THEN
        v_rast_index_name := v_dsm_staging || '_rast_gix';
        EXECUTE format(
            'CREATE INDEX IF NOT EXISTS %I ON %I.%I USING GIST (rast)',
            v_rast_index_name,
            current_schema(),
            v_dsm_staging
        );
    END IF;

    IF v_dtm_existed THEN
        EXECUTE format($sql$
            SELECT EXISTS (
                SELECT 1
                FROM pg_index i
                WHERE i.indrelid = to_regclass(%L)
                  AND i.indisvalid
                  AND i.indisready
                  AND pg_get_indexdef(i.indexrelid) ILIKE '%%USING gist (rast)%%'
            )
        $sql$, format('%I.%I', current_schema(), v_dtm_staging))
        INTO v_has_dtm_rast_gist;

        IF NOT v_has_dtm_rast_gist THEN
            v_rast_index_name := v_dtm_staging || '_rast_gix';
            EXECUTE format(
                'CREATE INDEX IF NOT EXISTS %I ON %I.%I USING GIST (rast)',
                v_rast_index_name,
                current_schema(),
                v_dtm_staging
            );
        END IF;
    END IF;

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

COMMENT ON FUNCTION gis_tilt_swap(VARCHAR, VARCHAR, VARCHAR) IS
  '把项目 staging 切换成 active 并自动登记 gis_tilt_product；DSM 必切，DTM 按 staging 是否存在自动切换；footprint 自动取自 active DSM 栅格';

-- ========================================================================================
-- 重建函数前清理
-- ========================================================================================
SELECT public.gis_drop_function('gis_ground_z');

-- =============================================================================
-- 函数名称：gis_ground_z
-- 函数功能：统一地面高程入口；点在项目区内走精细 DTM，区外/NoData 兜底走全省 gis_dem_henan。
-- 入参说明：p_geom 采样点几何（EPSG:4326），其他 SRID 自动转换。
-- 返回说明：返回地面高程 double precision；输入为 NULL 时返回 NULL。
-- 注意事项：footprint 是 polygon 走 GiST 索引；区内 DTM 是 NoData 时继续兜底全省 DEM。
-- =============================================================================
CREATE OR REPLACE FUNCTION gis_ground_z(p_geom geometry)
RETURNS double precision
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_dtm_table text;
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

  -- 2. 区内：统一调用 gis_dem_elevation_base 采样，不再自带 ST_Value，避免与核心函数重复实现
  --    该函数无数据时兜底返回 Z=0，本项目地面高程不可能为 0，用 0 判定 NoData 后继续兜底
  IF v_dtm_table IS NOT NULL AND to_regclass(v_dtm_table) IS NOT NULL THEN
    v_z := ST_Z(public.gis_dem_elevation_base(v_geom_4326, v_dtm_table));
    IF v_z IS NOT NULL AND v_z <> 0 THEN
      RETURN v_z;
    END IF;
  END IF;

  -- 3. 区外 或 区内 NoData → 全省 DEM
  RETURN ST_Z(public.gis_dem_elevation_base(p_geom, 'public.gis_dem_henan'));
END;
$$;

COMMENT ON FUNCTION gis_ground_z IS '统一地面高程入口：区内走精细 DTM，区外/NoData 兜底走全省 gis_dem_henan';

-- ========================================================================================
-- 重建函数前清理
-- ========================================================================================
SELECT public.gis_drop_function('gis_building_height_report');

-- =============================================================================
-- 函数名称：gis_building_height_report
-- 函数功能：输出项目区内所有建筑的标称/校准高度清单，用于校验矢量数据里 height 不准的部分。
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

-- ========================================================================================
-- 重建函数前清理
-- ========================================================================================
SELECT public.gis_drop_function('gis_tilt_building_refresh');

-- =============================================================================
-- 函数名称：gis_tilt_building_refresh
-- 函数功能：把项目建筑面连同标称高度、DSM 校准高度一起写入成果表 public.gis_tilt_building。
-- 入参说明：p_project_id 为项目ID（32位hex），用于定位 gis_buildings_<project_id>、gis_tilt_product 和 DSM active 表。
-- 返回说明：返回 code / table_name / msg / count，count 为本次写入的建筑数量。
-- 注意事项：成果表由 Doc/倾斜/倾斜建表.sql 中的 gis_tilt_building 建表语句先建好，本函数不隐式建表，避免与文档定义不一致；
--          按项目整体重写（先 DELETE 再 INSERT），重飞后不残留已拆除建筑；
--          屋顶 Z 取建筑面范围内 DSM 最大值，地面 Z 走 gis_ground_z（区内 DTM、区外兜底全省 DEM）。
-- =============================================================================
CREATE OR REPLACE FUNCTION public.gis_tilt_building_refresh(
    p_project_id VARCHAR
)
RETURNS TABLE (code integer, table_name text, msg text, count bigint)
LANGUAGE plpgsql
AS $$
DECLARE
    v_start_time timestamptz := clock_timestamp();
    v_project_id TEXT;
    v_building_table TEXT;
    v_building_reg REGCLASS;
    v_dsm_table TEXT;
    v_footprint GEOMETRY;
    v_period TEXT;
    v_id_col TEXT;
    v_rows BIGINT := 0;
    v_log_sql text;
BEGIN
    v_log_sql := format('SELECT * FROM public.gis_tilt_building_refresh(%L);', p_project_id);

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

    table_name := 'gis_tilt_building';

    -- 1. 成果表必须先按 Doc/倾斜/倾斜建表.sql 建好
    IF to_regclass(format('%I.%I', current_schema(), 'gis_tilt_building')) IS NULL THEN
        code := 404;
        msg := format('成果表不存在：%s.gis_tilt_building，请先执行 Doc/倾斜/倾斜建表.sql 中的建表语句，执行时间 %s 秒',
                      current_schema(), ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    -- 2. 取项目当前生效 DSM、期次和外廓（footprint 用于限定本项目建筑范围）
    SELECT b.active_table, b.footprint, b.active_period
      INTO v_dsm_table, v_footprint, v_period
    FROM public.gis_tilt_product b
    WHERE b.project_id = v_project_id
      AND b.block_code = 'default';

    IF v_dsm_table IS NULL OR v_footprint IS NULL THEN
        code := 400;
        msg := format('项目未在 gis_tilt_product 登记或 footprint 为空：%s，执行时间 %s 秒',
                      v_project_id, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    -- 3. 建筑表必须存在（由现有工程按项目建好）
    v_building_table := 'gis_buildings_' || v_project_id;
    v_building_reg := to_regclass(format('%I.%I', current_schema(), v_building_table));
    IF v_building_reg IS NULL THEN
        code := 404;
        msg := format('建筑表不存在：%s.%s，执行时间 %s 秒',
                      current_schema(), v_building_table, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    -- 4. 建筑主键列兼容 id / gid（现有建筑表两种写法都有）
    SELECT c.column_name INTO v_id_col
    FROM information_schema.columns c
    WHERE c.table_schema = current_schema()
      AND c.table_name = v_building_table
      AND c.column_name IN ('id', 'gid')
    ORDER BY CASE WHEN c.column_name = 'id' THEN 1 ELSE 2 END
    LIMIT 1;

    IF v_id_col IS NULL THEN
        code := 404;
        msg := format('建筑表缺少 id / gid 主键列：%s.%s，执行时间 %s 秒',
                      current_schema(), v_building_table, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
        count := 0;
        INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
        RETURN NEXT;
        RETURN;
    END IF;

    -- 同一项目不能并发重写，锁只在当前事务内有效
    PERFORM pg_advisory_xact_lock(hashtextextended('gis_tilt_building:' || v_project_id, 0));

    -- 5. 按项目整体重写：先删旧记录，避免重飞后残留已拆除建筑
    DELETE FROM public.gis_tilt_building WHERE project_id = v_project_id;

    -- 6. 逐建筑写入：建筑面 + 标称高度 + 地面Z + 屋顶Z + 反推高度
    EXECUTE format($sql$
        INSERT INTO public.gis_tilt_building
            (project_id, active_period, building_id, height_nominal, ground_z, roof_z, height_real, geom, updated_at)
        SELECT
            $1,
            $2,
            b.%1$s::text,
            NULLIF(btrim(b.height::text), '')::numeric,
            g.ground_z,
            r.roof_z,
            CASE WHEN r.roof_z IS NULL OR g.ground_z IS NULL THEN NULL ELSE r.roof_z - g.ground_z END,
            ST_SetSRID(ST_Force2D(b.geom), 4326),
            now()
        FROM %2$s AS b
        CROSS JOIN LATERAL (
            SELECT public.gis_ground_z(ST_Centroid(b.geom)) AS ground_z
        ) AS g
        CROSS JOIN LATERAL (
            SELECT COALESCE(
                     MAX((ST_SummaryStats(ST_Clip(rs.rast, 1, b.geom, true), 1, true)).max),
                     ST_Z(public.gis_dem_elevation_base(ST_Centroid(b.geom), $3))
                   ) AS roof_z
            FROM %3$s AS rs
            WHERE rs.rast && b.geom
        ) AS r
        WHERE b.geom IS NOT NULL
          AND b.geom && $4
    $sql$, v_id_col, v_building_reg, v_dsm_table)
    USING v_project_id, v_period, v_dsm_table, v_footprint;

    GET DIAGNOSTICS v_rows = ROW_COUNT;
    EXECUTE format('ANALYZE %I.%I', current_schema(), 'gis_tilt_building');

    code := 200;
    count := v_rows;
    msg := format('建筑数据已写入 %s.gis_tilt_building，项目=%s，期次=%s，共 %s 栋，执行时间 %s 秒',
        current_schema(), v_project_id, COALESCE(v_period, '未知'), v_rows,
        ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
    RETURN NEXT;
EXCEPTION WHEN OTHERS THEN
    code := 500;
    table_name := 'gis_tilt_building';
    msg := format('ERR %s: %s，执行时间 %s 秒', SQLSTATE, SQLERRM, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3));
    count := 0;
    INSERT INTO public.gis_error_log(code, msg, sqlstring) VALUES (code, msg, v_log_sql);
    RETURN NEXT;
END $$;

COMMENT ON FUNCTION gis_tilt_building_refresh IS
  '按项目把建筑面、标称高度和DSM校准高度写入成果表 gis_tilt_building（先删后插整体重写）';

-- ========================================================================================
-- 重建函数前清理
-- ========================================================================================
SELECT public.gis_drop_function('gis_mark_dsm_obstacle');

-- =============================================================================
-- 函数名称：gis_mark_dsm_obstacle
-- 函数功能：按项目当前生效 DSM，把项目网格中位于 DSM 下方（含净空）的体素标记为倾斜摄影障碍。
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
          -- 统一调用 gis_dem_elevation_base 采样，不再自带 ST_Value，避免与核心函数重复实现；
          -- 该函数无数据时兜底返回 Z=0，用 0 排除，避免把无 DSM 的网格点误标
          SELECT n.id,
                 ST_Z(public.gis_dem_elevation_base(n.geom2d, $3)) AS dsm_z
          FROM %I.%I AS n
          WHERE n.geom2d && $1
        )
        UPDATE %I.%I AS n
        SET block_mask = COALESCE(n.block_mask, 0) | 8,
            is_flyable = false
        FROM hits AS h
        WHERE n.id = h.id
          AND h.dsm_z IS NOT NULL
          AND h.dsm_z <> 0
          AND n.alt <= h.dsm_z + $2
    $sql$, current_schema(), v_grid_table, current_schema(), v_grid_table)
    USING v_footprint, p_clearance, v_dsm_table;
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

-- ========================================================================================
-- 重建函数前清理
-- ========================================================================================
SELECT public.gis_drop_function('gis_dem_patch_update');

-- =============================================================================
-- 函数名称：gis_dem_patch_update
-- 函数功能：把 gis_tilt_product 中项目的精细 DTM，物理覆盖回全省底图 gis_dem_henan。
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
