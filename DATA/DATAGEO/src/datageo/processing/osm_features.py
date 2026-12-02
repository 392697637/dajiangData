"""从 OSM 对象提取行政区及其他地理要素的点、线、面。"""

import json
from collections import Counter

import osmium
from shapely.errors import GEOSException
from shapely.geometry import mapping

from ..core.coordinates import osm_polygon
from ..storage.osm import TAG_RULES_BY_LAYER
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
            "admin_code_cn": tags.get("ref:admin:CN") or tags.get("ref:admin:CN:mca"),
            "representation": representation,
        },
    }


# 对应于同一个行政面的三类几何共用 OSM ID。
def _area_geometries(factory, obj):
    area = osm_polygon(factory, obj)
    return (
        ("polygon", "area", mapping(area)),
        ("line", "boundary", mapping(area.boundary)),
        ("point", "point_on_surface", mapping(area.representative_point())),
    )


# 为选中的点、线、面图层收集 Osmium 预筛选标签。
def _layer_keys(layers, categories):
    keys = set()
    area_keys = set()
    for layer in layers:
        rules = TAG_RULES_BY_LAYER.get(layer)
        if rules is None:
            continue
        for category in categories:
            target = area_keys if category == "polygon" else keys
            target.update(rules.TAG_KEYS.get(category, ()))
    return keys | area_keys, area_keys


# 闭合道路按线处理，area 标签决定线或面的使用范围。
def _matching_layers(tags, geometry, layers):
    area = tags.get("area")
    if (geometry == "line" and area == "yes") or (geometry == "polygon" and area == "no"):
        return
    for layer, rules in TAG_RULES_BY_LAYER.items():
        if layer in layers and geometry in rules.TAG_KEYS and rules.matches(tags, geometry):
            yield layer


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
    matches = tuple(_matching_layers(tags, category, layers))
    if not matches:
        return

    if category == "polygon":
        geometry = mapping(osm_polygon(factory, obj))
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
    keys, area_keys = _layer_keys(layers, categories)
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
