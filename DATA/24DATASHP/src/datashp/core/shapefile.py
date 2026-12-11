"""逐要素写出 Shapefile，完成后发布带来源和数量清单的导出目录。"""

import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import shapefile

from ..processing.attributes import collect_fields, format_value
from ..processing.layers import SHAPE_TYPES
from .coordinates import CRS_NOTE, prj_for


ATTRIBUTION = "© OpenStreetMap contributors（如数据来自 OSM）"
LICENSE_URL = "https://opendatacommons.org/licenses/odbl/1-0/"


class LayerWriter:
    """为每个几何类别缓存要素，finish 时统一推断字段并写出。"""

    # DBF 须先定义字段再写记录，因此先收集全部要素，收尾时一次落盘。
    def __init__(self, folder, settings, wanted):
        self.folder = folder
        self.settings = settings
        self.rows = {category: [] for category in wanted}

    def add(self, category, feature):
        self.rows[category].append((feature["geometry"], feature["properties"]))

    # 按类别推断字段、写出 Shapefile，并返回各类别的成果摘要。
    def finish(self):
        layers = {}
        for category, rows in self.rows.items():
            if not rows:
                continue
            fields, field_names = collect_fields(
                rows, self.settings.max_text_bytes, self.settings.encoding
            )
            path = self.folder / f"{category}.shp"
            count = _write_layer(path, category, rows, fields, field_names, self.settings)
            layers[category] = {
                "file": path.name,
                "features": count,
                "fields": [
                    {"name": field_names[key], "source": key, **definition}
                    for key, definition in fields.items()
                ],
            }
        return layers


# 在输出文件全部写完后移动整次运行目录，失败时只清理本次临时目录。
def export_run(output, source, collect, metadata, settings):
    base = output.resolve() / source.stem
    base.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    run = base / f"{now:%Y%m%dT%H%M%S}_{uuid4().hex[:6]}"
    with TemporaryDirectory(prefix=".building-", dir=base) as temporary:
        stage = Path(temporary) / "result"
        stage.mkdir()
        writer = LayerWriter(stage, settings, metadata["wanted"])
        report = collect(writer)
        layers = writer.finish()
        if not layers:
            raise ValueError(f"没有可导出的要素：{source}")
        manifest = {
            "source": str(source),
            "created_at": now.isoformat(),
            "encoding": settings.encoding,
            "crs": settings.crs,
            "crs_note": CRS_NOTE,
            "requested_geometries": list(metadata["wanted"]),
            "layers": layers,
            "attribution": metadata["attribution"],
            "license": metadata["license"],
            **report,
        }
        (stage / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        stage.rename(run)
    return {"source": str(source), "run": str(run), "layers": layers}


# 按类别写出一个 Shapefile，返回该图层的要素数量。
def _write_layer(path, category, rows, fields, field_names, settings):
    writer = shapefile.Writer(str(path), shapeType=SHAPE_TYPES[category], encoding=settings.encoding)
    for key, definition in fields.items():
        writer.field(field_names[key], definition["type"], definition["size"], definition["decimal"])

    for geometry, props in rows:
        shapes = _shapes(geometry, category)
        for shape in shapes:
            values = [format_value(props.get(key), fields[key], settings.max_text_bytes, settings.encoding)
                      for key in fields]
            writer.record(*values)
            if category == "point":
                writer.point(*shape)
            elif category == "line":
                writer.line([shape])
            else:
                writer.poly([shape])

    writer.close()
    _write_sidecars(path, settings)
    return len(rows)


# 把一个 GeoJSON 几何拆成该类别的若干坐标形状；Multi 几何逐成员写出。
def _shapes(geometry, category):
    kind = geometry.get("type")
    coordinates = geometry.get("coordinates")
    if kind == "Point":
        return [_xy(coordinates)]
    if kind == "MultiPoint":
        return [_xy(point) for point in coordinates]
    if kind == "LineString":
        return [[_xy(point) for point in coordinates]]
    if kind == "MultiLineString":
        return [[_xy(point) for point in line] for line in coordinates]
    if kind == "Polygon":
        return [_orient_ring(r) for r in coordinates]
    if kind == "MultiPolygon":
        return [_orient_ring(r) for polygon in coordinates for r in polygon]
    return []


# Shapefile 约定外环顺时针、内环逆时针；按带符号面积纠正方向。
def _orient_ring(ring, exterior=True):
    points = [_xy(point) for point in ring]
    signed_area = sum(
        points[i][0] * points[(i + 1) % len(points)][1]
        - points[(i + 1) % len(points)][0] * points[i][1]
        for i in range(len(points))
    )
    should_be_clockwise = exterior
    if len(points) >= 4 and ((signed_area > 0) != should_be_clockwise):
        points.reverse()
    return points


def _xy(point):
    return (float(point[0]), float(point[1]))


# 生成 .cpg 编码声明和 .prj 坐标参考声明。
def _write_sidecars(path, settings):
    path.with_suffix(".cpg").write_text(settings.encoding, encoding="ascii")
    path.with_suffix(".prj").write_text(prj_for(settings.crs), encoding="utf-8")
