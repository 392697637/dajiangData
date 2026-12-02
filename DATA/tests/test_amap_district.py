import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

from DATA.DATAGAODE.src.crawler import AmapPOICrawler


class AmapDistrictTests(unittest.TestCase):
    def setUp(self):
        self.crawler = AmapPOICrawler({"api_key": "test-key"})
        self.district_row = (
            "东昌府区", "371502", "聊城市", "山东省",
            36.3, 36.4, 115.9, 116.0,
        )
        output = redirect_stdout(io.StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)

    def connection(self, *rows):
        conn = Mock()
        conn.cursor.return_value.fetchone.side_effect = rows
        return conn

    def test_district_bounds_include_code_and_parent_names(self):
        conn = self.connection(None, None, self.district_row)
        with patch("psycopg2.connect", return_value=conn):
            bounds = self.crawler._get_region_bounds_from_db("东昌府区")

        self.assertEqual(bounds, {
            "name": "东昌府区", "name_en": "371502",
            "lat_min": 36.3, "lat_max": 36.4,
            "lng_min": 115.9, "lng_max": 116.0,
            "grid_size_km": 50, "level": "district",
            "city_name": "聊城市", "province_name": "山东省",
        })
        sql, params = conn.cursor.return_value.execute.call_args.args
        self.assertIn("FROM jc_xian", sql)
        self.assertEqual(params, ("东昌府区",))
        conn.close.assert_called_once()

    def test_district_crawl_filters_neighbors_and_uses_county_table(self):
        # Exercise both school searches and all-type searches through the crawl flow.
        pois = [
            {"id": "target", "adcode": "371502", "adname": "东昌府区"},
            {"id": "numeric-code", "adcode": 371502, "adname": "东昌府区"},
            {"id": "name-only", "adcode": [], "adname": "东昌府区"},
            {"id": "neighbor", "adcode": "371503", "adname": "相邻区"},
            {"id": "wrong-code", "adcode": "371503", "adname": "东昌府区"},
            {"id": "partial-name", "adname": "东昌府区新区"},
            {"id": "missing-region"},
        ]
        for keywords in ("学校", None):
            with self.subTest(keywords=keywords):
                bounds_conn = self.connection(None, None, self.district_row)
                code_conn = self.connection(None, None, ("371502", "东昌府区"))
                with (
                    patch("psycopg2.connect", side_effect=[bounds_conn, code_conn]),
                    patch.object(self.crawler, "_fetch_pois_polygon", return_value=pois + [pois[0]]),
                    patch.object(self.crawler, "_save_pois_to_db", return_value=3) as save_keywords,
                    patch.object(self.crawler, "_save_pois_to_db_with_comment", return_value=3) as save_all,
                ):
                    result = self.crawler.crawl_region(
                        "东昌府区", grid_size_m=50000, keywords=keywords,
                    )

                save = save_keywords if keywords else save_all
                save.assert_called_once()
                self.assertEqual(
                    [poi["id"] for poi in save.call_args.args[0]],
                    ["target", "numeric-code", "name-only"],
                )
                suffix = "_keywords" if keywords else ""
                self.assertEqual(result["tables"], [{
                    "table": "gis_poi_gd_371502" + suffix, "count": 3,
                }])
                self.assertEqual(result["db_count"], 3)
                self.assertEqual(result["metadata"]["region"], "东昌府区")
                bounds_conn.close.assert_called_once()
                code_conn.close.assert_called_once()

    def test_existing_province_and_city_lookups_stop_before_county_query(self):
        cases = [
            ("山东省", [("山东省", "370000", 34.0, 38.0, 114.0, 123.0)], "province"),
            ("聊城市", [None, ("聊城市", "371500", "山东省", 35.0, 37.0, 115.0, 117.0)], "city"),
        ]
        for name, rows, level in cases:
            with self.subTest(region=name):
                conn = self.connection(*rows)
                with patch("psycopg2.connect", return_value=conn):
                    bounds = self.crawler._get_region_bounds_from_db(name)
                self.assertEqual(bounds["level"], level)
                self.assertEqual(bounds["name"], name)
                self.assertEqual(conn.cursor.return_value.execute.call_count, len(rows))

    def test_unknown_district_preserves_missing_region_error(self):
        conn = self.connection(None, None, None)
        with patch("psycopg2.connect", return_value=conn):
            with self.assertRaisesRegex(Exception, "区域配置不存在"):
                self.crawler.crawl_region("不存在的区", grid_size_m=50000, keywords="学校")
        conn.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
