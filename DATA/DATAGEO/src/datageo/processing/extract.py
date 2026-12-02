"""从 OSM 对象提取行政区和其他公开地理要素的点、线、面。"""

import json
import sys
from collections import Counter
from pathlib import Path

import osmium
from shapely import make_valid
from shapely.errors import GEOSException
from shapely.geometry import mapping, shape

from ..storage.geojson import export_run
from .layers import layer_keys, matching_layers
from .levels import LEVEL_NAMES, PLACE_LEVELS, boundary_level, find_country, raw_level


GEOMETRY_ERRORS = (RuntimeError, ValueError, GEOSException, osmium.InvalidLocationError)


# 以带对象类型前缀的 OSM ID 关联同一行政区导出的点、线和面。
def _feature(tags, osm_type, osm_id, geometry, representation, original, level, level_source, country):
    code, code_source = country
    return {
        "type": "Feature",
        "id": f"{osm_type}/{osm_id}",
        "geometry": geometry,
        "properties": {
            "name": tags.get("name"),
            "name_zh": tags.get("name:zh"),
            "name_en": tags.get("name:en"),
            "osm_id": osm_id,
            "osm_type": osm_type,
            "country_code": code,
            "country_code_source": code_source,
            "admin_level": original,
            "level": level,
            "level_name": LEVEL_NAMES.get(level),
            "level_source": level_source,
            "place": tags.get("place"),
            "representation": representation,
        },
    }


# 将 Osmium 组装的面积对象转换为有效的面几何。
def _polygon(factory, obj):
    area = shape(json.loads(factory.create_multipolygon(obj)))
    if not area.is_valid:
        area = make_valid(area)
    if area.is_empty or area.geom_type not in {"Polygon", "MultiPolygon"}:
        raise ValueError("OSM 对象没有可用的面几何")
    return area


# 对应于同一个行政面的三类几何共用 OSM ID。
def _area_geometries(factory, obj):
    area = _polygon(factory, obj)
    return (
        ("polygon", "area", mapping(area)),
        ("line", "boundary", mapping(area.boundary)),
        ("point", "point_on_surface", mapping(area.representative_point())),
    )


# 识别非行政图层，保留坐标、来源编号和 OSM 原始标签。
def _write_common_layers(obj, factory, writer, layers, categories):
    if obj.is_area():
        category = "polygon"
        osm_type = "way" if obj.from_way() else "relation"
        osm_id = obj.orig_id()
    elif obj.is_way():
        category, osm_type, osm_id = "line", "way", obj.id
    elif obj.is_node():
        category, osm_type, osm_id = "point", "node", obj.id
    else:
        return

    if category not in categories:
        return
    tags = obj.tags
    matches = tuple(matching_layers(tags, category, layers))
    if not matches:
        return

    if category == "polygon":
        geometry = mapping(_polygon(factory, obj))
    elif category == "line":
        geometry = json.loads(factory.create_linestring(obj))
    else:
        geometry = json.loads(factory.create_point(obj))

    properties = {
        "name": tags.get("name"),
        "osm_id": osm_id,
        "osm_type": osm_type,
        "tags": {tag.k: tag.v for tag in tags},
    }
    for layer in matches:
        writer.add(category, layer, {
            "type": "Feature",
            "id": f"{osm_type}/{osm_id}",
            "geometry": geometry,
            "properties": {**properties, "layer": layer},
        })


# 按所选图层筛选 OSM 对象，并为有面数据的图层组装关系和闭合路径。
def _make_processor(path, location_index, layers, categories):
    keys, area_keys = layer_keys(layers, categories)
    if not keys and "admin" not in layers:
        return ()

    processor = osmium.FileProcessor(path).with_locations(location_index)
    if "admin" in layers:
        if not keys:
            return processor.with_areas(osmium.filter.TagFilter(("boundary", "administrative"))).with_filter(
                osmium.filter.TagFilter(("boundary", "administrative"), *(("place", place) for place in PLACE_LEVELS))
            )
        keys.update(("boundary", "place"))
        area_keys.add("boundary")
    if area_keys:
        processor.with_areas(osmium.filter.KeyFilter(*sorted(area_keys)))
    return processor.with_filter(osmium.filter.KeyFilter(*sorted(keys)))


# 流式输出图层，并统计提取包中无法组装成面的行政边界关系。
def extract_features(path, writer, country_hint, levels, layers, categories, wanted_levels, location_index):
    processor = _make_processor(path, location_index, layers, categories)
    factory = osmium.geom.GeoJSONFactory()
    source_relations = set()
    emitted_relations = set()
    skipped = Counter()
    common_layers = set(layers) - {"admin"}

    for obj in processor:
        if common_layers:
            try:
                _write_common_layers(obj, factory, writer, common_layers, categories)
            except GEOMETRY_ERRORS:
                skipped["geometry_errors"] += 1
        if "admin" not in layers:
            continue

        tags = obj.tags
        place = tags.get("place")
        administrative = tags.get("boundary") == "administrative"
        if not administrative and not (obj.is_node() and place in PLACE_LEVELS):
            continue
        if obj.is_relation():
            source_relations.add(obj.id)
            continue

        original = raw_level(tags)
        country = find_country(tags, country_hint)
        level, level_source = boundary_level(original, country[0], levels)
        if obj.is_node() and original is None and place in PLACE_LEVELS:
            level, level_source = PLACE_LEVELS[place], "place"
        selected = not wanted_levels or level in wanted_levels or original in wanted_levels

        try:
            if obj.is_area():
                osm_type = "way" if obj.from_way() else "relation"
                osm_id = obj.orig_id()
                if osm_type == "relation":
                    emitted_relations.add(osm_id)
                if not selected:
                    continue
                geometries = _area_geometries(factory, obj)
            elif obj.is_node() and "point" in categories and selected:
                osm_type, osm_id = "node", obj.id
                geometries = (("point", "source_node", json.loads(factory.create_point(obj))),)
            elif obj.is_way() and "line" in categories and selected and not obj.is_closed():
                osm_type, osm_id = "way", obj.id
                geometries = (("line", "source_way", json.loads(factory.create_linestring(obj))),)
            else:
                continue
        except GEOMETRY_ERRORS:
            skipped["geometry_errors"] += 1
            continue

        for category, representation, geometry in geometries:
            if category in categories:
                writer.add(category, level, _feature(
                    tags, osm_type, osm_id, geometry, representation, original, level, level_source, country
                ))

    return {
        "boundary_relations": len(source_relations),
        "relations_without_area": len(source_relations - emitted_relations),
        "geometry_errors": skipped["geometry_errors"],
    }


# 将一次 OSM 转换写入选定的成果位置。
def export_features(path, output, region, country_hint, levels, layers, categories, wanted_levels,
                    source_url, location_index, database=None):
    # 文件和数据库复用同一套要素解析和筛选逻辑。
    def collect(writer):
        return extract_features(Path(path), writer, country_hint, levels, layers, categories,
                                wanted_levels, location_index)

    if database is not None:
        from ..storage.postgis import save_to_database

        return save_to_database(database, region, collect)

    return export_run(
        Path(output),
        region,
        collect,
        {
            "source_file": path,
            "source_url": source_url,
            "country_code_hint": country_hint,
            "requested_layers": layers,
            "requested_geometries": categories,
            "requested_levels": sorted(set(map(str, wanted_levels))),
        },
    )


# 内部转换子进程通过标准输入接收配置，进程退出时释放磁盘索引的原生句柄。
def _run_worker():
    job = json.load(sys.stdin)
    job["levels"] = {
        code: {int(original): value for original, value in mapping.items()}
        for code, mapping in job["levels"].items()
    }
    print(export_features(**job))


if __name__ == "__main__":
    try:
        _run_worker()
    except (OSError, RuntimeError, ValueError, ImportError) as exc:
        print(exc, file=sys.stderr)
        raise SystemExit(1)
