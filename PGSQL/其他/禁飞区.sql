
-- =============================================================================
-- 北京禁飞区：一张表、一条数据；依赖PostGIS。
-- 中心点：东经116°23′27″、北纬39°54′10″；半径300000米。
-- 插入时沿WGS84椭球生成720段近似圆形面，geom保存二维水平范围。
-- =============================================================================
CREATE TABLE IF NOT EXISTS public.bo_no_fly_zone (
    id varchar(64) PRIMARY KEY,
    zone_name varchar(255) NOT NULL,
    center_geom geometry(Point, 4326) NOT NULL,
    radius_m double precision NOT NULL,
    geom geometry(Polygon, 4326) NOT NULL,
    remark varchar(1000)
);

COMMENT ON TABLE public.bo_no_fly_zone IS '禁飞区范围';
COMMENT ON COLUMN public.bo_no_fly_zone.id IS '禁飞区主键';
COMMENT ON COLUMN public.bo_no_fly_zone.zone_name IS '禁飞区名称';
COMMENT ON COLUMN public.bo_no_fly_zone.center_geom IS 'WGS84中心点，X经度、Y纬度';
COMMENT ON COLUMN public.bo_no_fly_zone.radius_m IS '半径，单位：米';
COMMENT ON COLUMN public.bo_no_fly_zone.geom IS '根据中心点和半径生成的WGS84二维区域面';
COMMENT ON COLUMN public.bo_no_fly_zone.remark IS '垂直范围、管制时间及覆盖范围说明';

WITH params AS (
    SELECT ST_SetSRID(ST_MakePoint(
               116.0 + 23.0 / 60.0 + 27.0 / 3600.0,
               39.0 + 54.0 / 60.0 + 10.0 / 3600.0
           ), 4326) AS center_geom,
           300000::double precision AS radius_m
), boundary AS (
    SELECT ST_MakeLine(
               ST_Project(p.center_geom::geography, p.radius_m, radians(s.step * 0.5))::geometry
               ORDER BY s.step
           ) AS ring
    FROM params p CROSS JOIN generate_series(0, 719) AS s(step)
)
INSERT INTO public.bo_no_fly_zone (id, zone_name, center_geom, radius_m, geom, remark)
SELECT
    'BEIJING-300KM',
    '北京禁飞区（半径300公里）',
    p.center_geom,
    p.radius_m,
    ST_MakePolygon(ST_AddPoint(b.ring, ST_StartPoint(b.ring))),
    '垂直范围：地（水）面至无限高；全天24小时管制。覆盖范围说明：北京全域、天津全域、河北大部分地区，并延伸至山西东部、内蒙古中南部、山东北部、辽宁部分区域以及渤海海域，总面积超过28万平方公里。'
FROM params p CROSS JOIN boundary b
WHERE true
ON CONFLICT (id) DO UPDATE
SET zone_name = EXCLUDED.zone_name,
    center_geom = EXCLUDED.center_geom,
    radius_m = EXCLUDED.radius_m,
    geom = EXCLUDED.geom,
    remark = EXCLUDED.remark;




SELECT gis_drop_function('gis_airspace_project');

-- ============================================================
-- 函数名称： gis_airspace_project
-- 函数功能： 动态创建项目专属电子围栏表，并自动导入相交的禁飞区、试飞区数据
-- 参数说明：
--   p_project_id    text        输入参数：项目唯一ID（用于生成表名）
--   p_geom_json     text        输入参数：项目范围的GeoJSON多边形字符串
-- 返回值： 标准TABLE结构
--   code        integer     状态码：200=执行成功 400=参数错误/无数据 500=执行异常
--   msg         varchar     状态描述信息
--   tablename   varchar     生成的项目电子围栏表名
--   count       bigint      导入围栏数据总条数
-- 注意事项：执行前会删除同名项目围栏表后重建；依赖PostGIS和源围栏、省份试飞区数据表。
-- ============================================================
CREATE OR REPLACE FUNCTION gis_airspace_project(
    p_project_id text,  -- 输入：项目唯一ID
    p_geom_json text    -- 输入：项目范围GeoJSON字符串
)
RETURNS TABLE (
    code integer,       -- 返回：状态码
    msg varchar,        -- 返回：状态信息
    table_name varchar, -- 返回：生成的表名
    count bigint        -- 返回：数据条数
)
LANGUAGE plpgsql
AS $$
DECLARE
  -- 说明：
    -- 1. 本函数按项目ID动态生成一张独立电子围栏表，表名规则为 gis_airspace_{项目ID}。
    -- 2. 查询数据来源包含固定禁飞区表 wrj_jfq_dj，以及项目范围相交省份对应的试飞区表。
    -- 3. 源表字段可能不完全一致，下面通过 information_schema.columns 判断字段是否存在，缺失字段统一补 NULL。
    -- 4. 动态对象名统一使用 format('%I', ...) 拼接，避免表名、索引名等标识符注入风险。
    v_target_table text := 'gis_airspace_' || p_project_id;  -- 最终生成的项目电子围栏表名
    v_geom geometry;                                               -- 存储解析后的项目范围空间几何对象
    v_sql text := '';                                              -- 动态拼接的查询/插入SQL语句
    v_table_suffix text;                                           -- 循环中：省份试飞区表名后缀
    v_row_count BIGINT := 0;                                       -- 插入数据的总行数
    v_columns text[];                                              -- 存储源表的字段名数组
    v_start_time timestamptz := clock_timestamp();                  -- 函数开始时间，用于统一返回耗时
    v_log_sql text;                                               -- 当前函数调用SQL，用于错误日志
BEGIN
    v_log_sql := format('SELECT * FROM public.gis_airspace_project(%L, %L);',
        p_project_id, p_geom_json);

    -- =============================================
    -- 第一步：必填参数合法性校验
    -- =============================================
    -- 判断项目ID和GeoJSON是否为空
    IF p_project_id IS NULL OR p_project_id = '' OR p_geom_json IS NULL OR p_geom_json = '' THEN
        -- 为空则返回参数错误
        INSERT INTO public.gis_error_log(code, msg, sqlstring)
        VALUES (400, format('项目ID或地理范围GeoJSON不能为空，执行时间 %s 秒',
            ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3)), v_log_sql);
        RETURN QUERY SELECT 400, format('项目ID或地理范围GeoJSON不能为空，执行时间 %s 秒',
            ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3))::varchar, ''::varchar, 0::bigint;
        RETURN;
    END IF;

    -- =============================================
    -- 第二步：解析项目范围GeoJSON
    -- =============================================
    BEGIN
        -- 将GeoJSON字符串转为几何对象，并设置坐标系为WGS84(4326)
        v_geom := ST_SetSRID(ST_GeomFromGeoJSON(p_geom_json), 4326);
    -- 捕获GeoJSON解析异常
    EXCEPTION WHEN OTHERS THEN
        INSERT INTO public.gis_error_log(code, msg, sqlstring)
        VALUES (400, format('GeoJSON格式错误：%s，执行时间 %s 秒',
            SQLERRM, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3)), v_log_sql);
        RETURN QUERY SELECT 400, format('GeoJSON格式错误：%s，执行时间 %s 秒',
            SQLERRM, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3))::varchar, ''::varchar, 0::bigint;
        RETURN;
    END;

    -- =============================================
    -- 第三步：删除已存在的旧表
    -- =============================================
    -- 安全删除已存在的项目围栏表，避免冲突
    EXECUTE format('DROP TABLE IF EXISTS %I', v_target_table);

    -- =============================================
    -- 第四步：创建全新的项目电子围栏表
    -- =============================================
    -- 创建标准结构的电子围栏表
     -- 注意：geom统一使用4326坐标系；area保存基于geography计算的平方米面积。
    -- fence_type用于区分围栏来源类型：1=禁飞区，3=试飞区。
    EXECUTE format('
        CREATE TABLE %I (
            id             BIGSERIAL PRIMARY KEY,  -- 自增主键
            area_id        integer,                -- 区域ID
            name           varchar(254),           -- 名称
            lat            float8,                 -- 中心点纬度
            lng            float8,                 -- 中心点经度
            radius         float8,                 -- 半径
            fence_type     varchar(254),           -- 围栏类型（1=禁飞区,3=试飞区）
            level          float8,                 -- 等级
            color          varchar(254),           -- 颜色
            city           varchar(254),           -- 城市
            address        varchar(254),           -- 地址
            description    varchar(254),           -- 描述
            height         float8,                 -- 高度
            begin_at       float8,                 -- 开始时间
            end_at         float8,                 -- 结束时间
            create_time    timestamptz DEFAULT now(), -- 创建时间，默认当前时间
            area           numeric,                -- 面积
            geom           geometry(Geometry, 4326) -- 空间几何对象
        )', v_target_table);

    EXECUTE format('COMMENT ON TABLE %I IS %L', v_target_table, '项目空域表');

    -- =============================================
    -- 第六步：获取禁飞区表字段
    -- =============================================
    -- 查询禁飞区表wrj_jfq_dj的所有字段名，存入数组（使用别名避免与输出列名冲突）
    SELECT array_agg(c.column_name) INTO v_columns
    FROM information_schema.columns c
    WHERE c.table_schema = 'public' AND c.table_name = 'wrj_jfq_dj';

    -- =============================================
    -- 第七步：拼接禁飞区查询SQL
    -- =============================================
    -- 动态拼接禁飞区查询SQL，兼容字段不存在自动补NULL
    -- 这里先生成基础SELECT，不立即执行；最终会作为INSERT INTO ... SELECT ...的一部分写入项目表。
    -- WHERE ST_Intersects(geom, $1) 中的 $1 由 EXECUTE ... USING v_geom 绑定，避免把GeoJSON文本直接拼进SQL。
    v_sql := format('
        SELECT
            gid::integer AS area_id,             -- 区域ID
            name,                                -- 名称
            ST_Y(ST_Centroid(geom)) AS lat,      -- 几何中心点纬度
            ST_X(ST_Centroid(geom)) AS lng,      -- 几何中心点经度
            %s AS radius,                        -- 半径（兼容字段）
            ''1'' AS fence_type,                 -- 围栏类型：1=禁飞区
            %s AS level,                         -- 等级（兼容字段）
            %s AS color,                         -- 颜色（兼容字段）
            %s AS city,                          -- 城市（兼容字段）
            %s AS address,                       -- 地址（兼容字段）
            %s AS description,                   -- 描述（兼容字段）
            %s AS height,                        -- 高度（兼容字段）
            %s AS begin_at,                      -- 开始时间（兼容字段）
            %s AS end_at,                        -- 结束时间（兼容字段）
            now() AS create_time,                -- 创建时间
            ST_Area(geom::geography) AS area,    -- 地理面积（平方米）
            geom                                 -- 空间几何
        FROM wrj_jfq_dj
        WHERE ST_Intersects(geom, $1)',          -- 空间相交筛选条件

        -- 判断字段是否存在，存在则取字段，不存在则置NULL
        CASE WHEN 'radius' = ANY(v_columns) THEN 'radius' ELSE 'NULL::float8' END,
        CASE WHEN 'level'   = ANY(v_columns) THEN '"level"' ELSE 'NULL::float8' END,
        CASE WHEN 'color'   = ANY(v_columns) THEN 'color' ELSE 'NULL::varchar(254)' END,
        CASE WHEN 'city'    = ANY(v_columns) THEN 'city' ELSE 'NULL::varchar(254)' END,
        CASE WHEN 'address' = ANY(v_columns) THEN 'address' ELSE 'NULL::varchar(254)' END,
        CASE WHEN 'descriptio' = ANY(v_columns) THEN 'descriptio'
             WHEN 'description' = ANY(v_columns) THEN 'description'
             ELSE 'NULL::varchar(254)' END,
        CASE WHEN 'height'   = ANY(v_columns) THEN 'height' ELSE 'NULL::float8' END,
        CASE WHEN 'begin_at' = ANY(v_columns) THEN 'begin_at' ELSE 'NULL::float8' END,
        CASE WHEN 'end_at'   = ANY(v_columns) THEN 'end_at' ELSE 'NULL::float8' END
    );

    -- =============================================
    -- 第八步：遍历省份试飞区表
    -- =============================================
    -- 循环查询与项目范围相交的省份，并获取对应的试飞区表名（使用别名避免歧义）
     -- jc_sheng.wrj_sfky_table保存省份试飞区表名；只处理与项目范围相交且表名非空的省份。
    FOR v_table_suffix IN
        SELECT DISTINCT s."wrj_sfky_table"
        FROM jc_sheng s
        WHERE ST_Intersects(s.geom, v_geom)
          AND s."wrj_sfky_table" IS NOT NULL AND s."wrj_sfky_table" != ''
    LOOP
        -- 获取当前试飞区表的所有字段
         -- 不同省份试飞区表结构可能不一致，因此每次循环都重新读取字段列表。
        SELECT array_agg(c.column_name) INTO v_columns
        FROM information_schema.columns c
        WHERE c.table_schema = 'public' AND c.table_name = v_table_suffix;

        -- 拼接UNION ALL，追加试飞区数据，fence_type=3
        -- 使用%I安全引用试飞区表名；空间筛选仍复用同一个$1项目范围几何。
        v_sql := v_sql || format('
            UNION ALL
            SELECT
                id::integer AS area_id,             -- 区域ID
                name,                                -- 名称
                ST_Y(ST_Centroid(geom)) AS lat,      -- 中心点纬度
                ST_X(ST_Centroid(geom)) AS lng,      -- 中心点经度
                %s AS radius,                        -- 半径（兼容字段）
                ''3'' AS fence_type,                 -- 围栏类型：3=试飞区
                %s AS level,                         -- 等级（兼容字段）
                %s AS color,                         -- 颜色（兼容字段）
                %s AS city,                          -- 城市（兼容字段）
                %s AS address,                       -- 地址（兼容字段）
                %s AS description,                   -- 描述（兼容字段）
                %s AS height,                        -- 高度（兼容字段）
                %s AS begin_at,                      -- 开始时间（兼容字段）
                %s AS end_at,                        -- 结束时间（兼容字段）
                now() AS create_time,                -- 创建时间
                ST_Area(geom::geography) AS area,    -- 面积
                geom                                 -- 空间几何
            FROM %I
            WHERE ST_Intersects(geom, $1)',         -- 相交筛选

            CASE WHEN 'radius' = ANY(v_columns) THEN 'radius' ELSE 'NULL::float8' END,
            CASE WHEN 'level'   = ANY(v_columns) THEN '"level"' ELSE 'NULL::float8' END,
            CASE WHEN 'color'   = ANY(v_columns) THEN 'color' ELSE 'NULL::varchar(254)' END,
            CASE WHEN 'city'    = ANY(v_columns) THEN 'city' ELSE 'NULL::varchar(254)' END,
            CASE WHEN 'address' = ANY(v_columns) THEN 'address' ELSE 'NULL::varchar(254)' END,
            CASE WHEN 'descriptio' = ANY(v_columns) THEN 'descriptio'
                 WHEN 'description' = ANY(v_columns) THEN 'description'
                 ELSE 'NULL::varchar(254)' END,
            CASE WHEN 'height'   = ANY(v_columns) THEN 'height' ELSE 'NULL::float8' END,
            CASE WHEN 'begin_at' = ANY(v_columns) THEN 'begin_at' ELSE 'NULL::float8' END,
            CASE WHEN 'end_at'   = ANY(v_columns) THEN 'end_at' ELSE 'NULL::float8' END,
            v_table_suffix
        );
    END LOOP;

    -- =============================================
    -- 第九步：执行插入数据
    -- =============================================
    -- 如果拼接的SQL不为空，则执行插入
    IF v_sql <> '' THEN
        -- 执行INSERT，把查询到的禁飞区+试飞区数据写入项目表
        EXECUTE format('
            INSERT INTO %I (
                area_id, name, lat, lng, radius, fence_type, level,
                color, city, address, description, height, begin_at, end_at, create_time, area, geom
            ) %s', v_target_table, v_sql
        ) USING v_geom;  -- 传入项目范围几何对象
        -- 获取实际插入的行数
        GET DIAGNOSTICS v_row_count = ROW_COUNT;
    END IF;

    IF v_row_count > 0 THEN
        -- 数据写入完成后再创建索引，兼顾建表速度和GeoServer/Cesium查询性能
        EXECUTE format(
            'CREATE INDEX %I ON %I USING GIST (geom) WHERE geom IS NOT NULL',
            'ix_' || v_target_table || '_geom',
            v_target_table
        );

        EXECUTE format(
            'CREATE INDEX %I ON %I (fence_type) WHERE geom IS NOT NULL',
            'ix_' || v_target_table || '_ft_nn',
            v_target_table
        );

        EXECUTE format('ANALYZE %I', v_target_table);
    END IF;

    -- =============================================
    -- 第十步：返回结果
    -- =============================================
    -- 根据插入行数返回成功或无数据
    IF v_row_count > 0 THEN
        RETURN QUERY SELECT 200, format('执行成功，电子围栏已生成，执行时间 %s 秒',
            ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3))::varchar, v_target_table::varchar, v_row_count;
    ELSE
        INSERT INTO public.gis_error_log(code, msg, sqlstring)
        VALUES (400, format('未查询到相交电子围栏数据，执行时间 %s 秒',
            ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3)), v_log_sql);
        RETURN QUERY SELECT 400, format('未查询到相交电子围栏数据，执行时间 %s 秒',
            ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3))::varchar, v_target_table::varchar, 0::bigint;
    END IF;

-- =============================================
-- 异常捕获
-- =============================================
-- 捕获所有未处理异常，返回500错误
EXCEPTION WHEN OTHERS THEN
    INSERT INTO public.gis_error_log(code, msg, sqlstring)
    VALUES (500, format('执行异常：%s，执行时间 %s 秒',
        SQLERRM, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3)), v_log_sql);
    -- 兜底异常处理：保留数据库原始错误信息，便于接口调用方定位失败原因。
    RETURN QUERY SELECT 500, format('执行异常：%s，执行时间 %s 秒',
        SQLERRM, ROUND(EXTRACT(epoch FROM clock_timestamp() - v_start_time)::numeric, 3))::varchar, v_target_table::varchar, 0::bigint;
END;
$$;
COMMENT ON FUNCTION gis_airspace_project(text, text) IS '生成项目空域表';
