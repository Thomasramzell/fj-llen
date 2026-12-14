import json

import pytest

from fjallen_pipeline.config import BBox, load_config
from fjallen_pipeline.fetch import lantmateriet as lm
from fjallen_pipeline.fetch.credentials import MissingCredentialsError, load_credentials


def dtm_item(tile: str) -> dict:
    # Shape taken from a real stac-hojd search response (item 678_39).
    folder = f"{tile[:2]}_{tile.split('_')[1][0]}"
    return {
        "id": tile,
        "collection": "dtm-cog",
        "bbox": [12.95, 61.139, 13.14, 61.23],
        "properties": {"datetime": "2022-08-12T12:00:00Z", "proj:code": "EPSG:5845"},
        "assets": {
            "data": {
                "href": f"https://dl1.lantmateriet.se/hojd/data/grid/mhm/{folder}/m{tile}.tif",
                "type": "image/tiff; application=geotiff; profile=cloud-optimized",
            }
        },
    }


def test_expected_tiles_for_world():
    names = lm.expected_dtm_tiles(load_config().bbox)
    assert len(names) == 20  # 5 rows (674-678) x 4 columns (38-41)
    assert names[0] == "m674_38" and names[-1] == "m678_41"
    assert "m678_39" in names  # Högfjällshotellet / Tandådalen


def test_tiles_cover_world():
    bbox = load_config().bbox
    tiles = [lm.dtm_tile_bounds(n) for n in lm.expected_dtm_tiles(bbox)]
    assert min(t.min_e for t in tiles) <= bbox.min_e
    assert max(t.max_e for t in tiles) >= bbox.max_e
    assert min(t.min_n for t in tiles) <= bbox.min_n
    assert max(t.max_n for t in tiles) >= bbox.max_n


def test_tiles_on_exact_boundary():
    assert lm.expected_dtm_tiles(BBox(390000, 400000, 6780000, 6790000)) == ["m678_39"]


def test_plan_dtm_picks_wanted_tiles(tmp_path):
    bbox = BBox(390000, 400000, 6780000, 6790000)
    items = [dtm_item("678_39"), dtm_item("678_40")]
    plan = lm.plan_dtm_downloads(items, bbox, tmp_path)
    assert [d.name for d in plan] == ["m678_39"]
    assert plan[0].dest == tmp_path / "m678_39.tif"
    assert plan[0].url.endswith("/m678_39.tif")


def test_plan_dtm_reports_missing(tmp_path):
    with pytest.raises(RuntimeError, match="m678_40"):
        lm.plan_dtm_downloads(
            [dtm_item("678_39")], BBox(390000, 410000, 6780000, 6790000), tmp_path
        )


def test_plan_ortho_keeps_newest(tmp_path):
    def ortho(coll, ident, dt):
        return {
            "id": ident,
            "collection": coll,
            "bbox": [13.0, 61.1, 13.05, 61.12],
            "properties": {"datetime": dt},
            "assets": {"data": {"href": f"https://example.invalid/{coll}/{ident}.tif"}},
        }

    items = [ortho("orto-w2-2016", "a", "2016-07-01"), ortho("orto-w2-2022", "b", "2022-07-01")]
    plan = lm.plan_ortho_downloads(items, tmp_path)
    assert [d.name for d in plan] == ["orto-w2-2022_b"]


class FakeResponse:
    def __init__(self, status=200, payload=None, body=b"", headers=None):
        self.status_code = status
        self.ok = status < 400
        self._payload = payload
        self._body = body
        self.headers = headers or {"Content-Length": str(len(body))}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        yield self._body


class FakeSession:
    def __init__(self, pages=None, body=b"", status=200):
        self.pages = list(pages or [])
        self.body = body
        self.status = status
        self.posts = []
        self.gets = 0

    def post(self, url, **kw):
        self.posts.append((url, kw["json"]))
        return FakeResponse(payload=self.pages.pop(0))

    def get(self, url, **kw):
        self.gets += 1
        return FakeResponse(self.status, body=self.body)

    def head(self, url, **kw):
        return FakeResponse(headers={"Content-Length": str(len(self.body))})


def test_search_follows_next_links():
    pages = [
        {
            "features": [dtm_item("678_39")],
            "links": [{"rel": "next", "href": "https://x/search?page=2"}],
        },
        {"features": [dtm_item("678_40")], "links": []},
    ]
    session = FakeSession(pages)
    items = list(lm.search_items(session, "https://x", [0, 0, 1, 1], ["dtm-cog"]))
    assert [i["id"] for i in items] == ["678_39", "678_40"]
    assert session.posts[1][0] == "https://x/search?page=2"
    assert session.posts[0][1]["collections"] == ["dtm-cog"]


def test_download_writes_and_skips_complete(tmp_path):
    session = FakeSession(body=b"tiffdata")
    dl = lm.Download("m678_39", "https://x/m678_39.tif", tmp_path / "dtm" / "m678_39.tif")
    sha = lm.download(session, dl, ("u", "p"))
    assert dl.dest.read_bytes() == b"tiffdata"
    assert sha == lm.sha256_of(dl.dest)
    assert lm.download(session, dl, ("u", "p")) == sha
    assert session.gets == 1  # second call skipped the body download


def test_download_explains_auth_failure(tmp_path):
    session = FakeSession(status=401)
    dl = lm.Download("m", "https://x/m.tif", tmp_path / "m.tif")
    with pytest.raises(PermissionError, match="Geotorget"):
        lm.download(session, dl, ("u", "p"))
    assert not dl.dest.exists()


def test_manifest_roundtrip(tmp_path):
    f = tmp_path / "a.tif"
    f.write_bytes(b"x")
    manifest = tmp_path / "manifest.json"
    lm.write_manifest(manifest, {"a.tif": {"sha256": lm.sha256_of(f)}})
    assert lm.verify_manifest(manifest) == []
    f.write_bytes(b"changed")
    assert lm.verify_manifest(manifest) == ["a.tif"]
    assert json.loads(manifest.read_text())["a.tif"]["sha256"]


def test_credentials_from_env_file(tmp_path, monkeypatch):
    monkeypatch.delenv("LM_USERNAME", raising=False)
    monkeypatch.delenv("LM_PASSWORD", raising=False)
    env = tmp_path / ".env"
    env.write_text("# comment\nLM_USERNAME=anna\nLM_PASSWORD='s3cret'\n")
    creds = load_credentials(env)
    assert (creds.username, creds.password) == ("anna", "s3cret")
    assert "s3cret" not in repr(creds)


def test_credentials_missing(tmp_path, monkeypatch):
    monkeypatch.delenv("LM_USERNAME", raising=False)
    monkeypatch.delenv("LM_PASSWORD", raising=False)
    with pytest.raises(MissingCredentialsError):
        load_credentials(tmp_path / "nope.env")
