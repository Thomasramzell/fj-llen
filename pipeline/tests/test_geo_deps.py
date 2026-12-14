import pytest

from fjallen_pipeline.config import load_config
from fjallen_pipeline.fetch.lantmateriet import bbox_to_wgs84

pytest.importorskip("pyproj")


def test_search_box_contains_world_corners():
    lon0, lat0, lon1, lat1 = bbox_to_wgs84(load_config().bbox)
    # Corners computed independently when the box was approved.
    for lat, lon in [
        (60.8461, 12.8837),
        (60.8547, 13.5275),
        (61.2274, 12.8582),
        (61.2361, 13.5097),
    ]:
        assert lon0 < lon < lon1 and lat0 < lat < lat1


def test_osm_timestamp_read_from_header(tmp_path):
    osmium = pytest.importorskip("osmium")
    from fjallen_pipeline.fetch.osm import osm_timestamp

    path = tmp_path / "t.osm.pbf"
    header = osmium.io.Header()
    header.set("osmosis_replication_timestamp", "2026-12-13T21:21:00Z")
    writer = osmium.SimpleWriter(str(path), header=header)
    writer.add_node(osmium.osm.mutable.Node(id=1, location=(13.0, 61.0)))
    writer.close()
    assert osm_timestamp(path) == "2026-12-13T21:21:00Z"
