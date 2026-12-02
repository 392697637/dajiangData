"""读取行政区划与聚落标签，生成可对应的点、线、面要素。"""

import json
import sys
from collections import Counter
from pathlib import Path

import osmium
from shapely import make_valid
from shapely.errors import GEOSException
from shapely.geometry import mapping, shape

from .export import export_run
from .levels import LEVEL_NAMES, PLACE_LEVELS, boundary_level, find_country, raw_level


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


# 对应于同一个行政面的三类几何共用 OSM ID。
def _area_geometries(factory, obj):
    area = shape(json.loads(factory.create_multipolygon(obj)))
    if not area.is_valid:
        area = make_valid(area)
    if area.is_empty or area.geom_type not in {"Polygon", "MultiPolygon"}:
        raise ValueError("行政区对象没有可用的面几何")
    return (
        ("polygon", "area", mapping(area)),
        ("line", "boundary", mapping(area.boundary)),
        ("point", "point_on_surface", mapping(area.representative_point())),
    )


# 流式处理 OSM 数据，并统计提取包中无法组装成面的边界关系。
def extract_boundaries(path, writer, country_hint, levels, categories, wanted_levels, location_index):
    processor = osmium.FileProcessor(path).with_locations(location_index)
    processor.with_areas(osmium.filter.TagFilter(("boundary", "administrative")))
    processor.with_filter(osmium.filter.TagFilter(
        ("boundary", "administrative"), *(("place", place) for place in PLACE_LEVELS)
    ))
    factory = osmium.geom.GeoJSONFactory()
    source_relations = set()
    emitted_relations = set()
    skipped = Counter()

    for obj in processor:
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
        except (RuntimeError, ValueError, GEOSException, osmium.InvalidLocationError):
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


# 将一次 OSM 转换及其元数据发布到新的 GeoJSON 批次目录。
def export_boundaries(path, output, region, country_hint, levels, categories, wanted_levels,
                      source_url, location_index):
    return export_run(
        Path(output),
        region,
        lambda writer: extract_boundaries(
            Path(path), writer, country_hint, levels, categories, wanted_levels, location_index
        ),
        {
            "source_file": path,
            "source_url": source_url,
            "country_code_hint": country_hint,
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
    print(export_boundaries(**job))


if __name__ == "__main__":
    try:
        _run_worker()
    except (OSError, RuntimeError, ValueError) as exc:
        print(exc, file=sys.stderr)
        raise SystemExit(1)
