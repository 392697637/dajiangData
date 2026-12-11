"""读取 Geofabrik 免费 Shapefile 压缩包中的矢量图层。"""

import re
from contextlib import ExitStack
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile

import shapefile

from ...processing.geojson_features import collect_features
from ...processing.layers import LAYERS
from ...processing.levels import boundary_level, load_level_map
from ..shapefile import shape_features


# 面图层带 _a 后缀，文件末尾的数字表示同一图层的分卷。
_LAYERS = {
    "adminareas_a": ("admin", "polygon"),
    "buildings_a": ("building", "polygon"),
    "roads": ("road", "line"),
    "railways": ("railway", "line"),
    "waterways": ("water", "line"),
    "water_a": ("water", "polygon"),
    "landuse_a": ("landuse", "polygon"),
    "places": ("place", "point"),
    "pois": ("poi", "point"),
}
_CLASS_FIELDS = {
    "building": "building_type", "road": "road_class", "railway": "railway_type",
    "water": "water_type", "landuse": "landuse_type", "place": "place_type", "poi": "category",
}


def _members(archive, source):
    names = {name.lower(): name for name in archive.namelist()}
    selected = []
    for name in sorted(names):
        match = re.fullmatch(r"(?:gis_)?osm_(.+)_free_\d+\.shp", PurePosixPath(name).name)
        info = _LAYERS.get(match[1]) if match else None
        if info:
            layer, category = info
            if source.layer in ("all", layer) and category in source.geometries:
                stem = name.removesuffix(".shp")
                if stem + ".dbf" not in names:
                    raise ValueError(f"Geofabrik ZIP 缺少 {stem}.dbf")
                selected.append((stem, layer))
    if not selected:
        raise ValueError("Geofabrik ZIP 未包含与 layer 和 geometries 匹配的图层")
    return names, selected


def validate_zip(path, source):
    try:
        with ZipFile(path) as archive:
            _members(archive, source)
    except BadZipFile as exc:
        raise ValueError("下载内容不是有效的 Geofabrik Shapefile ZIP") from exc


def _map_properties(properties, layer, source, levels):
    mapped = {"layer": layer}
    if layer in _CLASS_FIELDS and properties.get("fclass"):
        mapped[_CLASS_FIELDS[layer]] = properties["fclass"]
    if layer == "poi":
        mapped["category_code"] = properties.get("code")
    if layer == "admin" and properties.get(source.level_field) is None:
        code = str(properties.get("code", ""))
        original = int(code) - 1200 if re.fullmatch(r"12(?:0[1-9]|1[01])", code) else None
        mapped[source.level_field] = boundary_level(original, source.country_code, levels)[0]
    for key, original in source.property_map.items():
        if properties.get(key) is None and properties.get(original) is not None:
            mapped[key] = properties[original]
    return mapped


def collect_shapefiles(path, source, writer, transformer):
    """逐图层读取 ZIP，沿用 GeoJSON 几何校验和统一表分发。"""
    requested = set(LAYERS) if source.layer == "all" else {source.layer}
    fields = {name: getattr(source, name) for name in ("id_field", "level_field", "code_field", "country_code", "admin_level")}
    levels = load_level_map()
    geometry_errors = 0
    try:
        with ZipFile(path) as archive:
            names, selected = _members(archive, source)
            for stem, layer in selected:
                with ExitStack() as stack:
                    files = {
                        ext: stack.enter_context(archive.open(names[f"{stem}.{ext}"]))
                        for ext in ("shp", "dbf", "shx") if f"{stem}.{ext}" in names
                    }
                    reader = stack.enter_context(shapefile.Reader(**files, encoding=source.encoding or "utf-8"))
                    report = collect_features(
                        shape_features(reader), writer, {**fields, "layer": layer}, source.geometries,
                        transformer=transformer,
                        map_properties=lambda properties: _map_properties(properties, layer, source, levels),
                    )
                    geometry_errors += report["geometry_errors"]
    except (BadZipFile, shapefile.ShapefileException) as exc:
        raise ValueError("Geofabrik Shapefile ZIP 读取失败") from exc
    return {
        "geometry_errors": geometry_errors, "relations_without_area": 0,
        "missing_layers": sorted(requested - {layer for _, layer in selected}),
    }
