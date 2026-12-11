"""按名称或区划编码查找 PostgreSQL 中的行政区范围。"""

from psycopg2 import sql

from ..config import DEFAULT_DISTRICT_GRID_SIZE_KM


# 全名和编码优先匹配，简称须唯一，重名时列出上级地名和编码。
def find_region(connection, name):
    tables = (
        ("jc_sheng", "shengname", "shengcode", "province", 200, ()),
        ("jc_shi", "shiname", "shicode", "city", 100, ("shengname",)),
        ("jc_xian", "xianname", "xiancode", "district", DEFAULT_DISTRICT_GRID_SIZE_KM, ("shengname", "shiname")),
    )
    exact, partial = [], []
    by_code = name.isdecimal()
    with connection.cursor() as cursor:
        for table, name_column, code_column, level, grid_size_km, parents in tables:
            cursor.execute("SELECT to_regclass(%s)", (table,))
            if cursor.fetchone()[0] is None:
                continue
            name_field = sql.Identifier(name_column)
            if by_code:
                condition = sql.SQL("(to_jsonb(area) ->> %s) = %s")
                params = (code_column, name)
            else:
                condition = sql.SQL("(strpos({name}, %s) > 0 OR strpos(%s, {name}) > 0)").format(name=name_field)
                params = (name, name)
            query = sql.SQL(
                """
                SELECT {name}, ST_YMin(geom), ST_YMax(geom), ST_XMin(geom), ST_XMax(geom),
                       to_jsonb(area) - 'geom'
                FROM {table} AS area
                WHERE {condition} AND {name} <> ''
                  AND geom IS NOT NULL AND NOT ST_IsEmpty(geom)
                """
            ).format(name=name_field, table=sql.Identifier(table), condition=condition)
            cursor.execute(query, params)

            for area_name, south, north, west, east, attributes in cursor.fetchall():
                code = str(attributes.get(code_column) or "").strip()
                parent_names = dict.fromkeys(
                    attributes[column] for column in parents
                    if attributes.get(column) and attributes[column] != area_name
                )
                full_name = "".join((*parent_names, area_name))
                region = {
                    "name": area_name,
                    "name_en": code or area_name,
                    "code": code,
                    "level": level,
                    "lat_min": south,
                    "lat_max": north,
                    "lng_min": west,
                    "lng_max": east,
                    "grid_size_km": grid_size_km,
                }
                label = f"{full_name}（{code}）" if code else full_name
                if by_code or name in {area_name, full_name, *(parent + area_name for parent in parent_names)}:
                    exact.append((label, region))
                elif name in area_name:
                    partial.append((label, region))

    matches = exact or partial
    if len(matches) > 1:
        candidates = "、".join(sorted(label for label, _ in matches))
        raise ValueError(f"行政区名称有多个匹配：{name}。请使用上级地名或区划编码。候选：{candidates}")
    return matches[0][1] if matches else None
