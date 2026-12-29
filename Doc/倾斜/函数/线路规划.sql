-- 倾斜项目单段规划 V2。依赖 3.1 粗网格、3.3 围栏检测及长度函数、gis_flight_paths。
-- 使用已完成打标的项目网格。经纬度为 EPSG:4326，高程和搜索上限为同一基准的米值。
-- p_algorithm: astar / dijkstra，p_movement: 6 / 18 / 26。
-- p_distance_mode: euclidean / manhattan / chebyshev，影响搜索代价；返回长度始终按米计算。
-- 200 成功，400 输入或端点错误，404 缺表或不可达，429 达到最大展开节点数。
-- 示例（坐标须落在可飞单元内）：
-- SELECT code, msg, total_distance, smooth_waypoints
-- FROM public.gis_astar_3d_flight_plan_v2(
--     113.469, 34.8115, 120, 113.481, 34.8208, 120,
--     p_project_id => '2c95908e958f3b75019593551f520126',
--     p_algorithm => 'astar', p_movement => 26, p_distance_mode => 'euclidean'
-- );

CREATE OR REPLACE FUNCTION public.gis_astar_3d_search_v2(
    p_grid_table regclass,
    p_start_point geometry,
    p_end_point geometry,
    p_safe_altitude double precision,
    p_algorithm text DEFAULT 'astar',
    p_movement integer DEFAULT 26,
    p_distance_mode text DEFAULT 'euclidean',
    p_max_nodes integer DEFAULT 100000
)
RETURNS TABLE (
    code integer, msg text, path_ids bigint[], path_line geometry(LineStringZ,4326),
    total_distance double precision, expanded_nodes bigint
)
LANGUAGE plpgsql AS $$
DECLARE
    v_project varchar;
    v_algorithm text := lower(trim(p_algorithm));
    v_mode text := lower(trim(p_distance_mode));
    v_axes integer;
    v_step double precision;
    v_point geometry;
    v_node record;
    v_start bigint;
    v_goal bigint;
    v_current record;
    v_neighbor record;
    v_neighbor_sql text;
    v_next_g double precision;
    v_line geometry;
BEGIN
    expanded_nodes := 0;
    SELECT substr(c.relname, length('gis_grid_nodes_') + 1) INTO v_project
    FROM pg_class c
    WHERE c.oid = p_grid_table AND c.relnamespace = 'public'::regnamespace
      AND c.relkind = 'r' AND c.relname ~ '^gis_grid_nodes_[0-9a-fA-F]{32}$';
    IF v_project IS NULL THEN
        RAISE EXCEPTION '需要 public 下的项目粗网格表' USING ERRCODE = '22023';
    END IF;
    IF v_algorithm IS NULL OR v_algorithm NOT IN ('astar','dijkstra')
       OR p_movement IS NULL OR p_movement NOT IN (6,18,26)
       OR v_mode IS NULL OR v_mode NOT IN ('euclidean','manhattan','chebyshev')
       OR p_max_nodes IS NULL OR p_max_nodes < 1 THEN
        RAISE EXCEPTION '请检查算法、邻域、距离模式及搜索节点上限' USING ERRCODE = '22023';
    END IF;
    v_axes := CASE p_movement WHEN 6 THEN 1 WHEN 18 THEN 2 ELSE 3 END;

    -- 3.1 从 0 米起按相同米制步长生成三个方向，z=1 的 alt 即分辨率。
    EXECUTE format('SELECT alt FROM %s WHERE z = 1 LIMIT 1', p_grid_table) INTO v_step;
    IF v_step IS NULL THEN
        -- 只有底层时，从相邻纬度行恢复水平步长。
        EXECUTE format('SELECT round(abs(a.lat-b.lat)*111320)
                        FROM %1$s a JOIN %1$s b ON b.x=a.x AND b.y=a.y+1 AND b.z=0
                        WHERE a.z=0 LIMIT 1', p_grid_table) INTO v_step;
    END IF;
    IF v_step IS NULL OR v_step <= 0 OR v_step >= 'Infinity'::float8 THEN
        RAISE EXCEPTION '无法从网格高度层或相邻纬度行确定步长' USING ERRCODE = '22023';
    END IF;

    FOREACH v_point IN ARRAY ARRAY[p_start_point, p_end_point] LOOP
        IF v_point IS NULL OR ST_GeometryType(v_point) <> 'ST_Point'
           OR ST_IsEmpty(v_point) OR ST_SRID(v_point) <> 4326 OR ST_Z(v_point) IS NULL
           OR NOT (ST_X(v_point) BETWEEN -180 AND 180 AND ST_Y(v_point) BETWEEN -90 AND 90
                   AND ST_Z(v_point) BETWEEN 0 AND p_safe_altitude
                   AND p_safe_altitude < 'Infinity'::float8) OR p_safe_altitude IS NULL THEN
            RAISE EXCEPTION '起终点须为有效的 4326 三维点，高度须在 0 到搜索上限之间' USING ERRCODE = '22023';
        END IF;
        -- 先定位所在列和高度层，再检查可飞状态，避免跨障碍吸附到远处节点。
        EXECUTE format($q$
            WITH col AS (
                SELECT x,y FROM %1$s WHERE z = 0 ORDER BY geom2d <-> $1 LIMIT 1
            )
            SELECT n.* FROM %1$s n JOIN col USING (x,y)
            WHERE n.z = round(ST_Z($1) / $2)::bigint
        $q$, p_grid_table) INTO v_node USING v_point, v_step;
        IF v_node.id IS NULL OR v_node.is_flyable IS NOT TRUE OR v_node.block_mask IS DISTINCT FROM 0
           OR v_node.alt > p_safe_altitude
           OR abs(v_node.lat - ST_Y(v_point)) * 111320 > v_step / 2 + 0.001
           OR abs(v_node.lon - ST_X(v_point)) * 111320 * cos(radians(v_node.lat)) > v_step / 2 + 0.001
           OR public.gis_flight_point_in_fence(v_point, v_project)
           OR public.gis_flight_line_intersects_fence(ST_MakeLine(v_point, v_node.geom), v_project) THEN
            code := 400;
            msg := CASE WHEN v_start IS NULL THEN '起点' ELSE '终点' END || '超出网格、超高或受阻';
            RETURN NEXT;
            RETURN;
        END IF;
        IF v_start IS NULL THEN
            v_start := v_node.id;
        ELSE
            v_goal := v_node.id;
        END IF;
    END LOOP;

    IF ST_OrderingEquals(p_start_point, p_end_point) THEN
        code := 400;
        msg := '起点与终点重合';
        RETURN NEXT;
        RETURN;
    END IF;

    -- 仅记录已发现节点。开放集合按 f 排序，同分时优先走累计代价较大的节点。
    CREATE TEMP TABLE tilt_search_v2 (
        nid bigint PRIMARY KEY, x integer, y integer, z integer, geom geometry,
        g float8, f float8, parent bigint, closed boolean DEFAULT false
    ) ON COMMIT DROP;
    CREATE INDEX ON tilt_search_v2 (f, g DESC, nid) WHERE NOT closed;
    EXECUTE format('INSERT INTO pg_temp.tilt_search_v2 (nid,x,y,z,geom,g,f)
                    SELECT id,x,y,z,geom,0,0 FROM %s WHERE id=$1', p_grid_table) USING v_start;

    -- 对角移动时检查所有中间格，二维对角检查 2 格，三维对角检查 6 格。
    -- 使用规则网格下标差乘分辨率，避免将经纬度的度数与高度米数相加。
    v_neighbor_sql := format($q$
        WITH neighbors AS (
            SELECT n.id,n.x,n.y,n.z,n.geom,
                   abs(n.x-$1)+abs(n.y-$2)+abs(n.z-$3) AS axes,
                   abs(n.x-$5) AS dx, abs(n.y-$6) AS dy, abs(n.z-$7) AS dz
            FROM %1$s n
            WHERE n.x BETWEEN $1-1 AND $1+1 AND n.y BETWEEN $2-1 AND $2+1
              AND n.z BETWEEN $3-1 AND $3+1 AND n.alt <= $4
              AND n.is_flyable AND n.block_mask = 0
        )
        SELECT n.*, step.new_g,
               CASE WHEN $9 = 'dijkstra' THEN 0
                    WHEN $8 = 'manhattan' THEN n.dx+n.dy+n.dz
                    WHEN $8 = 'chebyshev' THEN greatest(n.dx,n.dy,n.dz)
                    ELSE sqrt(n.dx::float8*n.dx+n.dy::float8*n.dy+n.dz::float8*n.dz)
               END AS heuristic
        FROM neighbors n
        CROSS JOIN LATERAL (
            SELECT $11 + $12 * CASE $8 WHEN 'manhattan' THEN n.axes
                                       WHEN 'chebyshev' THEN 1 ELSE sqrt(n.axes) END AS new_g
        ) step
        LEFT JOIN pg_temp.tilt_search_v2 s ON s.nid=n.id
        WHERE n.axes BETWEEN 1 AND $10 AND s.closed IS NOT TRUE
          AND (s.g IS NULL OR s.g > step.new_g)
          AND (n.axes = 1 OR (
              SELECT count(*) FROM %1$s b
              WHERE b.x IN ($1,n.x) AND b.y IN ($2,n.y) AND b.z IN ($3,n.z)
                AND b.is_flyable AND b.block_mask = 0 AND b.alt <= $4
          ) = (1 << n.axes))
    $q$, p_grid_table);

    LOOP
        SELECT * INTO v_current FROM pg_temp.tilt_search_v2
        WHERE NOT closed ORDER BY f, g DESC, nid LIMIT 1;
        IF NOT FOUND THEN
            code := 404;
            msg := '当前高度和障碍条件下无可达路径';
            EXIT;
        END IF;
        IF v_current.nid = v_goal THEN
            WITH RECURSIVE route AS (
                SELECT nid, parent, geom, 0 AS seq FROM pg_temp.tilt_search_v2 WHERE nid=v_goal
                UNION ALL
                SELECT s.nid, s.parent, s.geom, r.seq+1
                FROM route r JOIN pg_temp.tilt_search_v2 s ON s.nid=r.parent
            )
            SELECT array_agg(nid ORDER BY seq DESC), ST_MakeLine(geom ORDER BY seq DESC)
            INTO path_ids, v_line FROM route;
            v_line := ST_AddPoint(ST_AddPoint(v_line, p_start_point, 0), p_end_point);
            path_line := public.gis_linestring_remove_duplicate_points(v_line);
            total_distance := public.gis_linestring_length_m(path_line);
            code := 200;
            msg := '网格搜索成功';
            EXIT;
        END IF;
        IF expanded_nodes >= p_max_nodes THEN
            code := 429;
            msg := '达到搜索节点上限';
            EXIT;
        END IF;
        UPDATE pg_temp.tilt_search_v2 SET closed=true WHERE nid=v_current.nid;
        expanded_nodes := expanded_nodes + 1;
        FOR v_neighbor IN EXECUTE v_neighbor_sql USING
            v_current.x,v_current.y,v_current.z,p_safe_altitude,
            v_node.x,v_node.y,v_node.z,v_mode,v_algorithm,v_axes,v_current.g,v_step
        LOOP
            v_next_g := v_neighbor.new_g;
            IF public.gis_flight_line_intersects_fence(
                ST_MakeLine(v_current.geom, v_neighbor.geom), v_project
            ) THEN
                CONTINUE;
            END IF;
            INSERT INTO pg_temp.tilt_search_v2 AS s (nid,x,y,z,geom,g,f,parent)
            VALUES (v_neighbor.id,v_neighbor.x,v_neighbor.y,v_neighbor.z,v_neighbor.geom,
                    v_next_g,v_next_g + v_step * v_neighbor.heuristic,v_current.nid)
            ON CONFLICT (nid) DO UPDATE SET g=excluded.g, f=excluded.f, parent=excluded.parent
            WHERE excluded.g < s.g;
        END LOOP;
    END LOOP;
    DROP TABLE pg_temp.tilt_search_v2;
    RETURN NEXT;
EXCEPTION WHEN invalid_parameter_value THEN
    code := 400;
    msg := SQLERRM;
    RETURN NEXT;
END;
$$;

-- 入口只调用 V2 搜索。保留旧入口的前 11 个位置参数和返回列。
-- p_safe_altitude 是搜索高度上限。仅支持原始折线，避免平滑或直线捷径跨过已打标的体素。
-- p_force_gen 为兼容参数，始终重算。可选保存结果，历史表无算法字段，不参与 V2 缓存。
CREATE OR REPLACE FUNCTION public.gis_astar_3d_flight_plan_v2(
    p_start_lon double precision, p_start_lat double precision, p_start_alt double precision,
    p_end_lon double precision, p_end_lat double precision, p_end_alt double precision,
    p_safe_altitude double precision DEFAULT 120,
    p_height_mode double precision DEFAULT 0,
    p_force_gen boolean DEFAULT true,
    p_project_id varchar DEFAULT NULL,
    p_create_user varchar DEFAULT NULL,
    p_algorithm text DEFAULT 'astar',
    p_movement integer DEFAULT 26,
    p_distance_mode text DEFAULT 'euclidean',
    p_force_grid boolean DEFAULT true,
    p_save_result boolean DEFAULT false,
    p_max_nodes integer DEFAULT 100000
)
RETURNS TABLE (
    code integer, msg text, id integer, project_id char(32),
    create_user varchar(32), create_time timestamp, update_user varchar(32), update_time timestamp,
    del_flag boolean, start_point geometry(PointZ,4326), end_point geometry(PointZ,4326),
    safe_altitude double precision, path_line geometry(LineStringZ,4326),
    smooth_path_line geometry(LineStringZ,4326), waypoints jsonb, smooth_waypoints jsonb,
    total_distance double precision, smooth_ratio double precision
)
LANGUAGE plpgsql AS $$
DECLARE
    v_table regclass;
    v_result record;
    v_path public.gis_flight_paths%ROWTYPE;
BEGIN
    IF p_project_id IS NULL OR p_project_id !~ '^[0-9a-fA-F]{32}$'
       OR p_height_mode IS DISTINCT FROM 0 OR p_force_grid IS NOT TRUE
       OR length(p_create_user) > 32 THEN
        RETURN QUERY SELECT 400, '需要 32 位十六进制项目 ID、高度模式 0、强制网格搜索及 32 字以内的用户名'::text, (NULL::public.gis_flight_paths).*;
        RETURN;
    END IF;
    v_table := to_regclass(format('public.%I', 'gis_grid_nodes_' || p_project_id));
    IF v_table IS NULL THEN
        RETURN QUERY SELECT 404, '项目网格表不存在'::text, (NULL::public.gis_flight_paths).*;
        RETURN;
    END IF;
    v_path.project_id := p_project_id;
    v_path.create_user := p_create_user;
    v_path.start_point := ST_SetSRID(ST_MakePoint(p_start_lon,p_start_lat,p_start_alt),4326);
    v_path.end_point := ST_SetSRID(ST_MakePoint(p_end_lon,p_end_lat,p_end_alt),4326);
    v_path.safe_altitude := p_safe_altitude;
    SELECT * INTO v_result FROM public.gis_astar_3d_search_v2(
        v_table, v_path.start_point, v_path.end_point, p_safe_altitude,
        p_algorithm, p_movement, p_distance_mode, p_max_nodes
    );
    IF v_result.code IS DISTINCT FROM 200 THEN
        RETURN QUERY SELECT v_result.code, v_result.msg, (NULL::public.gis_flight_paths).*;
        RETURN;
    END IF;
    v_path.path_line := v_result.path_line;
    v_path.smooth_path_line := v_path.path_line;
    v_path.smooth_ratio := 0;
    v_path.total_distance := v_result.total_distance;
    SELECT jsonb_agg(jsonb_build_object('lon',ST_X(dp.geom),'lat',ST_Y(dp.geom),'alt',ST_Z(dp.geom))
                     ORDER BY dp.path)
    INTO v_path.waypoints FROM ST_DumpPoints(v_path.path_line) dp;
    v_path.smooth_waypoints := v_path.waypoints;

    IF p_save_result THEN
        INSERT INTO public.gis_flight_paths AS fp (
            project_id, create_user, update_user, start_point, end_point, safe_altitude,
            path_line, smooth_path_line, waypoints, smooth_waypoints, total_distance, smooth_ratio
        ) VALUES (
            p_project_id, p_create_user, p_create_user, v_path.start_point, v_path.end_point,
            p_safe_altitude, v_path.path_line, v_path.smooth_path_line, v_path.waypoints,
            v_path.smooth_waypoints, v_path.total_distance, 0
        ) RETURNING fp.* INTO v_path;
    END IF;
    RETURN QUERY SELECT 200, format('V2 %s / %s / %s，展开 %s 个节点',
        p_algorithm,p_movement,p_distance_mode,v_result.expanded_nodes), v_path.*;
END;
$$;
