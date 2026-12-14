"""Download the OpenStreetMap extract for Sweden from Geofabrik.

The whole Sweden extract is kept as raw input; later stages read only the
world box from it. The extract's replication timestamp is recorded in the raw
data manifest so every build can say exactly which OSM snapshot it used.
"""

from __future__ import annotations

from pathlib import Path

from .lantmateriet import Download, HttpSession, download

GEOFABRIK_SWEDEN = "https://download.geofabrik.de/europe/sweden-latest.osm.pbf"


def fetch_osm(session: HttpSession, out_dir: Path, url: str = GEOFABRIK_SWEDEN) -> dict:
    dest = out_dir / Path(url).name
    sha = download(session, Download("osm", url, dest), auth=None)  # public, no login
    return {"file": dest.name, "sha256": sha, "source": url, "timestamp": osm_timestamp(dest)}


def osm_timestamp(path: Path) -> str | None:
    """Replication timestamp from the PBF header, if pyosmium is installed."""
    try:
        import osmium
    except ImportError:
        return None
    header = osmium.io.Reader(str(path), osmium.osm.osm_entity_bits.NOTHING).header()
    reader_ts = header.get("osmosis_replication_timestamp")
    return reader_ts or None
