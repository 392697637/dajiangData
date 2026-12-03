"""通过项目入口检查命令行帮助。"""

import json
import subprocess
import sys
from unittest.mock import Mock

import pytest

from datatiandi import main as cli
from datatiandi.core.crawler import TiandituPOICrawler

# 验证帮助包含查询范围、筛选和导出选项。
def test_cli_help():
    result = subprocess.run(
        [sys.executable, "-m", "datatiandi.main", "--help"],
        check=True,
        capture_output=True,
    )
    assert b"usage:" in result.stdout
    for flag in (b"--action", b"--bounds", b"--radius", b"--types", b"--output-geojson"):
        assert flag in result.stdout


# 验证周边半径按米传入，分类编码筛选结果并输出 lonlat 点位。
def test_point_geojson_uses_radius_m_and_native_coordinates(monkeypatch, tmp_path):
    config = {**cli.TIANDITU_CONFIG, "api_key": "test-key", "output_dir": tmp_path}
    monkeypatch.setattr(cli, "TIANDITU_CONFIG", config)
    monkeypatch.setattr(cli, "setup_logging", Mock())
    search = Mock(return_value={
        "status": {"infocode": 1000}, "count": "2", "resultType": 1,
        "pois": [
            {"hotPointID": "school", "lonlat": "113.60,34.70", "typeCode": "160105"},
            {"hotPointID": "other", "lonlat": "113.62,34.72", "typeCode": "160100"},
        ],
    })
    monkeypatch.setattr(TiandituPOICrawler, "_search", search)
    save = Mock()
    monkeypatch.setattr(TiandituPOICrawler, "_save_pois_to_db", save)

    assert cli.main([
        "--lat", "34.72", "--lng", "113.62", "--radius", "1000", "--keywords", "大专院校",
        "--types", "160105", "--output-geojson", "schools",
    ]) == 0
    request = search.call_args.args[0]
    assert (request["queryType"], request["queryRadius"], request["dataTypes"]) == ("3", "1000", "160105")
    result = json.loads((tmp_path / "schools.geojson").read_text(encoding="utf-8"))
    assert result["type"] == "FeatureCollection"
    assert [feature["geometry"]["coordinates"] for feature in result["features"]] == [[113.60, 34.70]]
    save.assert_not_called()


# 验证省略范围时在初始化采集前提示区县参数。
def test_search_requires_a_scope(monkeypatch, capsys):
    setup = Mock()
    monkeypatch.setattr(cli, "setup_logging", setup)

    with pytest.raises(SystemExit) as error:
        cli.main([])
    assert error.value.code == 2
    assert "请用 --region 指定区县名称或编码" in capsys.readouterr().err
    setup.assert_not_called()


# 验证显式全国范围按 100 公里网格查询，按名称逐项搜索后去重入库。
def test_explicit_nationwide_defaults_to_database(monkeypatch):
    config = {**cli.TIANDITU_CONFIG, "api_key": "test-key"}
    monkeypatch.setattr(cli, "TIANDITU_CONFIG", config)
    monkeypatch.setattr(cli, "setup_logging", Mock())
    search = Mock(return_value={"status": {"infocode": 1000}, "count": 1, "pois": [{"hotPointID": "point"}]})
    save = Mock(return_value=1)
    monkeypatch.setattr(TiandituPOICrawler, "_search", search)
    monkeypatch.setattr(TiandituPOICrawler, "_save_pois_to_db", save)

    assert cli.main(["--region", "中国", "--types", "学校,医院"]) == 0
    assert search.call_count == 2 * 3416
    assert [call.args[0]["keyWord"] for call in search.call_args_list[:2]] == ["学校", "医院"]
    assert save.call_args.args[0] == [{"hotPointID": "point"}]
    assert save.call_args.args[2]["grid_size_m"] == 100000


# 验证网格翻页不超过接口允许的偏移量，并提示未取完的数据。
def test_pagination_stops_at_provider_offset_limit(monkeypatch, capsys):
    crawler = TiandituPOICrawler(cli.TIANDITU_CONFIG)
    page = [{"hotPointID": str(index)} for index in range(100)]
    search = Mock(return_value={"status": {"infocode": "1000"}, "count": "603", "pois": page})
    monkeypatch.setattr(crawler, "_search", search)

    result = crawler._fetch_pois_paged({"keyWord": "学校", "queryType": "10", "polygon": "example"})
    assert len(result) == 400
    assert [call.args[0]["start"] for call in search.call_args_list] == ["0", "100", "200", "300"]
    assert "结果可能截断" in capsys.readouterr().out


# 验证接口错误中止整批输出，避免覆盖之前的采集结果。
def test_bounds_error_stops_export(monkeypatch):
    config = {**cli.TIANDITU_CONFIG, "api_key": "test-key"}
    monkeypatch.setattr(cli, "TIANDITU_CONFIG", config)
    monkeypatch.setattr(cli, "setup_logging", Mock())
    search = Mock(side_effect=[
        {"status": {"infocode": 1000}, "count": 1, "pois": [{"hotPointID": "point"}]},
        {"status": {"infocode": 2003, "cndesc": "参数错误"}},
    ])
    monkeypatch.setattr(TiandituPOICrawler, "_search", search)
    save = Mock()
    monkeypatch.setattr(TiandituPOICrawler, "_save_pois_to_db", save)

    assert cli.main(["--bounds", "113.55", "34.65", "113.75", "34.80", "--grid-size-km", "10"]) == 1
    assert search.call_count == 2
    save.assert_not_called()
