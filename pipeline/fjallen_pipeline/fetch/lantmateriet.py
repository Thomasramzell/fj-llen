"""Download Lantmäteriet data covering the world box via their STAC APIs.

Markhöjdmodell (collection `dtm-cog` in stac-hojd) is published as 10 x 10 km
cloud-optimised GeoTIFFs in SWEREF 99 TM / RH 2000 (EPSG:5845), named
`m{N // 10000}_{E // 10000}.tif` after the tile's south-west corner, e.g.
`m678_39.tif` covers N 6 780 000-6 790 000, E 390 000-400 000.

Orthophotos (stac-bild) are split into one collection per area and year; for
each tile we keep the most recent capture.

Searching is anonymous; downloading the assets requires a Geotorget login with
access granted to the product (HTTP Basic auth).
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from ..config import BBox

STAC_HOJD = "https://api.lantmateriet.se/stac-hojd/v1"
STAC_BILD = "https://api.lantmateriet.se/stac-bild/v1"
DTM_COLLECTION = "dtm-cog"
DTM_TILE_M = 10_000
CHUNK = 1 << 20


class HttpSession(Protocol):
    """The subset of `requests.Session` used here (lets tests inject a fake)."""

    def get(self, url: str, **kwargs: Any) -> Any: ...
    def head(self, url: str, **kwargs: Any) -> Any: ...
    def post(self, url: str, **kwargs: Any) -> Any: ...


def expected_dtm_tiles(bbox: BBox) -> list[str]:
    """Names of every Markhöjdmodell tile intersecting `bbox`, south-west first."""
    e0 = math.floor(bbox.min_e / DTM_TILE_M)
    e1 = math.ceil(bbox.max_e / DTM_TILE_M)
    n0 = math.floor(bbox.min_n / DTM_TILE_M)
    n1 = math.ceil(bbox.max_n / DTM_TILE_M)
    return [f"m{n}_{e}" for n in range(n0, n1) for e in range(e0, e1)]


def dtm_tile_bounds(name: str) -> BBox:
    """Inverse of the naming scheme: `m678_39` -> its SWEREF 99 TM extent."""
    n_part, e_part = name.removeprefix("m").split("_")
    min_n = int(n_part) * DTM_TILE_M
    min_e = int(e_part) * DTM_TILE_M
    return BBox(min_e, min_e + DTM_TILE_M, min_n, min_n + DTM_TILE_M)


def bbox_to_wgs84(bbox: BBox, margin_deg: float = 0.01) -> list[float]:
    """Lon/lat search box (STAC requires WGS84) that fully contains `bbox`."""
    from pyproj import Transformer

    t = Transformer.from_crs("EPSG:3006", "EPSG:4326", always_xy=True)
    lon_min, lat_min, lon_max, lat_max = t.transform_bounds(
        bbox.min_e, bbox.min_n, bbox.max_e, bbox.max_n, densify_pts=21
    )
    return [lon_min - margin_deg, lat_min - margin_deg, lon_max + margin_deg, lat_max + margin_deg]


def search_items(
    session: HttpSession, api: str, bbox_wgs84: list[float], collections: list[str] | None = None
) -> Iterator[dict]:
    """Yield every STAC item intersecting the box, following `next` links."""
    body: dict[str, Any] = {"bbox": bbox_wgs84, "limit": 100}
    if collections:
        body["collections"] = collections
    url: str | None = f"{api}/search"
    while url:
        resp = session.post(url, json=body, timeout=60)
        resp.raise_for_status()
        page = resp.json()
        yield from page.get("features", [])
        url, body = _next_link(page, body)


def _next_link(page: dict, body: dict) -> tuple[str | None, dict]:
    for link in page.get("links", []):
        if link.get("rel") == "next":
            return link["href"], link.get("body", body)
    return None, body


@dataclass(frozen=True)
class Download:
    name: str
    url: str
    dest: Path


def plan_dtm_downloads(items: Iterable[dict], bbox: BBox, out_dir: Path) -> list[Download]:
    """Pick the `data` asset of each wanted DTM tile. Raises if any tile is missing."""
    wanted = set(expected_dtm_tiles(bbox))
    found: dict[str, Download] = {}
    for item in items:
        name = "m" + item["id"]
        if name not in wanted:
            continue
        href = item["assets"]["data"]["href"]
        found[name] = Download(name, href, out_dir / f"{name}.tif")
    missing = sorted(wanted - found.keys())
    if missing:
        raise RuntimeError(f"STAC search did not return DTM tiles: {', '.join(missing)}")
    return [found[n] for n in sorted(found)]


def plan_ortho_downloads(items: Iterable[dict], out_dir: Path) -> list[Download]:
    """Keep the newest orthophoto per footprint.

    The same area is flown in several survey years, each in its own collection,
    so items are grouped by their (rounded) footprint and the latest capture wins.
    """
    newest: dict[tuple[float, ...], dict] = {}
    for item in items:
        key = tuple(round(v, 3) for v in item["bbox"])
        if key not in newest or _item_datetime(item) > _item_datetime(newest[key]):
            newest[key] = item
    downloads = []
    for item in sorted(newest.values(), key=lambda it: (it["collection"], it["id"])):
        href = item["assets"]["data"]["href"]
        name = f"{item['collection']}_{item['id']}"
        downloads.append(Download(name, href, out_dir / f"{name}.tif"))
    return downloads


def _item_datetime(item: dict) -> str:
    return item["properties"].get("datetime") or item["properties"].get("start_datetime", "")


def download(session: HttpSession, dl: Download, auth: tuple[str, str] | None) -> str:
    """Download one file (skipping it if already complete) and return its SHA-256."""
    dl.dest.parent.mkdir(parents=True, exist_ok=True)
    if dl.dest.exists():
        head = session.head(dl.url, auth=auth, allow_redirects=True, timeout=60)
        if head.ok and int(head.headers.get("Content-Length", -1)) == dl.dest.stat().st_size:
            return sha256_of(dl.dest)
    tmp = dl.dest.with_suffix(dl.dest.suffix + ".part")
    resp = session.get(dl.url, auth=auth, stream=True, timeout=300)
    if resp.status_code in (401, 403):
        raise PermissionError(
            f"Lantmäteriet refused {dl.url} (HTTP {resp.status_code}). Check your "
            "Geotorget login and that access to the product has been granted."
        )
    resp.raise_for_status()
    digest = hashlib.sha256()
    with open(tmp, "wb") as fh:
        for chunk in resp.iter_content(CHUNK):
            fh.write(chunk)
            digest.update(chunk)
    tmp.replace(dl.dest)
    return digest.hexdigest()


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def write_manifest(path: Path, entries: dict[str, dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def verify_manifest(path: Path) -> list[str]:
    """Return the files whose checksum no longer matches the manifest."""
    entries = json.loads(path.read_text(encoding="utf-8"))
    bad = []
    for rel, meta in entries.items():
        f = path.parent / rel
        if not f.exists() or sha256_of(f) != meta["sha256"]:
            bad.append(rel)
    return bad
