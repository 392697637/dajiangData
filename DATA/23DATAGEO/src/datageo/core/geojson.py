"""逐要素写出 GeoJSON，完成后发布带来源和数量清单的导出目录。"""

import json
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4


ATTRIBUTION = "© OpenStreetMap contributors"
LICENSE_URL = "https://opendatacommons.org/licenses/odbl/1-0/"


class LayerWriter:
    """为每个 GeoJSON 文件保持一个写入流。"""

    # 在同一运行中复用各图层的文件句柄和计数。
    def __init__(self, folder, stack, attribution):
        self.folder = folder
        self.stack = stack
        self.streams = {}
        self.counts = {}
        self.attribution = attribution

    # 按几何类型和图层名称输出，并保持合法的 FeatureCollection。
    def add(self, category, layer, feature):
        record = json.dumps(feature, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        key = f"{category}/{layer}.geojson"
        if key not in self.streams:
            path = self.folder / key
            path.parent.mkdir(parents=True, exist_ok=True)
            stream = self.stack.enter_context(path.open("w", encoding="utf-8", newline="\n"))
            header = {"type": "FeatureCollection", **self.attribution}
            stream.write(json.dumps(header, ensure_ascii=False)[:-1] + ', "features":[\n')
            self.streams[key] = stream
            self.counts[key] = 0
        stream = self.streams[key]
        if self.counts[key]:
            stream.write(",\n")
        stream.write(record)
        self.counts[key] += 1

    # 成功处理数据后闭合所有 GeoJSON 集合。
    def finish(self):
        for stream in self.streams.values():
            stream.write("\n]}\n")


# 在输出文件全部闭合后移动整次运行目录，失败时只清理本次临时目录。
def export_run(output, region, collect, metadata):
    base = output.resolve() / region
    base.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    run = base / f"{now:%Y%m%dT%H%M%S}_{uuid4().hex[:8]}"
    attribution = {"attribution": metadata.get("attribution", ATTRIBUTION),
                   "license": metadata.get("license", LICENSE_URL)}
    attribution = {key: value for key, value in attribution.items() if value is not None}
    with TemporaryDirectory(prefix=".building-", dir=base) as temporary:
        stage = Path(temporary) / "result"
        stage.mkdir()
        with ExitStack() as stack:
            writer = LayerWriter(stage, stack, attribution)
            report = collect(writer)
            writer.finish()
        manifest = {
            **metadata,
            "region": region,
            "created_at": now.isoformat(),
            **attribution,
            "files": writer.counts,
            **report,
        }
        (stage / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        stage.rename(run)
    return run
