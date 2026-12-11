"""按范围查询 OSM，并保留构建线、面所需的成员。"""

from decimal import Decimal
from xml.etree.ElementTree import ParseError, iterparse

from requests import Request

from ..processing.layers import LAYERS
from ..processing.levels import PLACE_LEVELS
from .geofabrik.mapping import TAG_RULES_BY_LAYER


def _coordinate(value):
    number = Decimal(str(value))
    return f"{number:.3f}" if number.as_tuple().exponent >= -3 else format(number, "f")


def query_url(source):
    west, south, east, north = source.bbox
    bbox = "(" + ",".join(map(_coordinate, (south, west, north, east))) + ")"
    layers = LAYERS if source.layer == "all" else (source.layer,)
    selectors = set()
    for layer in layers:
        if layer == "admin":
            selectors.add('nwr["boundary"="administrative"]')
            if "point" in source.geometries:
                places = "|".join(sorted(PLACE_LEVELS))
                selectors.add(f'node["place"~"^({places})$"]')
            continue
        for category, keys in TAG_RULES_BY_LAYER[layer].TAG_KEYS.items():
            if category not in source.geometries:
                continue
            kinds = {"point": "node", "line": "way", "polygon": "wr"}
            for key in keys:
                selector = f'{kinds[category]}["{key}"]'
                if key == "natural":
                    selector = ('node["natural"~"^(peak|volcano|saddle)$"]' if layer == "place"
                                else 'wr["natural"="water"]')
                selectors.add(selector)
    clauses = "".join(f"{selector}{bbox};" for selector in sorted(selectors))
    query = f"[out:xml][timeout:25];({clauses});(._;>>;);out body;"
    return Request("GET", source.url, params={"data": query}).prepare().url


def validate_osm_xml(path):
    """拒绝 HTML、错误消息或截断的 XML，逐个释放解析过的元素。"""
    try:
        with path.open("rb") as stream:
            events = iterparse(stream, events=("start", "end"))
            _, root = next(events)
            if root.tag != "osm":
                raise ValueError("响应缺少 OSM XML 根元素")
            for event, element in events:
                if event == "end":
                    if element.tag == "remark":
                        raise ValueError(f"Overpass 查询失败：{(element.text or '服务返回错误').strip()}")
                    root.clear()
    except (ParseError, StopIteration) as exc:
        raise ValueError("OSM XML 内容不完整或格式错误") from exc
