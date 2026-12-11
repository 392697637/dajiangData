"""从 geoBoundaries 元数据解析行政区划数据的下载地址。"""

from urllib.parse import urlsplit


def resolve_boundary_url(session, timeout, url):
    with session.get(url, timeout=timeout) as response:
        response.raise_for_status()
        payload = response.json()
    link = (payload.get("gjDownloadURL") or payload.get("simplifiedGeometryGeoJSON")
            if isinstance(payload, dict) else None)
    if not isinstance(link, str):
        raise ValueError("geoBoundaries 的接口未返回 GeoJSON 下载链接")
    parts = urlsplit(link)
    if parts.scheme != "https" or not parts.hostname:
        raise ValueError("geoBoundaries 的接口返回了无效的 HTTPS 下载链接")
    return link
