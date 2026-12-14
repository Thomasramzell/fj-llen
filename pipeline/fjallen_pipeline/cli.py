"""Command-line entry point: `fjallen-pipeline <command>`."""

from __future__ import annotations

import argparse
import json
import sys

from .config import DEFAULT_CONFIG, WorldConfig, load_config
from .paths import DataPaths


def cmd_info(cfg: WorldConfig, paths: DataPaths, args: argparse.Namespace) -> int:
    b = cfg.bbox
    print(f"Bounding box (EPSG:3006): E {b.min_e:.0f}-{b.max_e:.0f}, N {b.min_n:.0f}-{b.max_n:.0f}")
    print(f"Size: {b.width_m / 1000:.1f} x {b.height_m / 1000:.1f} km")
    print(f"Tiles: {cfg.grid.cols} x {cfg.grid.rows} of {cfg.grid.tile_size_m:.0f} m")
    print(f"LOD spacings (m): {[cfg.lod_spacing_m(k) for k in range(cfg.lod_levels)]}")
    print(f"Data directory: {paths.root}")
    print("Landmarks (tile, world x/z):")
    for name, (e, n) in cfg.landmarks.items():
        x, _, z = cfg.sweref_to_world(e, n)
        print(f"  {name:22s} tile {cfg.grid.tile_of(e, n)}  x={x:9.1f} z={z:9.1f}")
    return 0


def cmd_tiles(cfg: WorldConfig, paths: DataPaths, args: argparse.Namespace) -> int:
    """List the Markhöjdmodell files needed, for manual download."""
    from .fetch.lantmateriet import dtm_tile_bounds, expected_dtm_tiles

    names = expected_dtm_tiles(cfg.bbox)
    print(f"{len(names)} Markhöjdmodell tiles (10 x 10 km) -> {paths.dtm}")
    for name in names:
        t = dtm_tile_bounds(name)
        print(f"  {name}.tif   E {t.min_e:.0f}-{t.max_e:.0f}  N {t.min_n:.0f}-{t.max_n:.0f}")
    return 0


def cmd_fetch(cfg: WorldConfig, paths: DataPaths, args: argparse.Namespace) -> int:
    import requests

    from .fetch import lantmateriet as lm
    from .fetch.credentials import load_credentials
    from .fetch.osm import fetch_osm

    targets = set(args.only or ["dtm", "osm"])
    session = requests.Session()
    session.headers["User-Agent"] = "fjallen-pipeline/0.1"
    manifest = _load_json(paths.raw_manifest)
    bbox_wgs84 = lm.bbox_to_wgs84(cfg.bbox)

    lm_targets = targets & {"dtm", "ortho"}
    creds = load_credentials() if lm_targets else None
    auth = (creds.username, creds.password) if creds else None

    if "dtm" in targets:
        items = lm.search_items(session, lm.STAC_HOJD, bbox_wgs84, [lm.DTM_COLLECTION])
        plan = lm.plan_dtm_downloads(items, cfg.bbox, paths.dtm)
        _run_downloads(session, plan, auth, paths, manifest, "Lantmäteriet Markhöjdmodell")

    if "ortho" in targets:
        items = lm.search_items(session, lm.STAC_BILD, bbox_wgs84)
        plan = lm.plan_ortho_downloads(items, paths.ortho)
        _run_downloads(session, plan, auth, paths, manifest, "Lantmäteriet Ortofoto")

    if "osm" in targets:
        print("OpenStreetMap: Sweden extract from Geofabrik")
        entry = fetch_osm(session, paths.osm)
        rel = (paths.osm / entry["file"]).relative_to(paths.raw).as_posix()
        manifest[rel] = {
            "sha256": entry["sha256"],
            "source": entry["source"],
            "osm_timestamp": entry["timestamp"],
        }
        lm.write_manifest(paths.raw_manifest, manifest)

    print(f"Done. Manifest: {paths.raw_manifest}")
    return 0


def _run_downloads(session, plan, auth, paths: DataPaths, manifest: dict, label: str) -> None:
    from .fetch.lantmateriet import download, write_manifest

    print(f"{label}: {len(plan)} files")
    for i, dl in enumerate(plan, 1):
        print(f"  [{i}/{len(plan)}] {dl.dest.name}", flush=True)
        sha = download(session, dl, auth)
        manifest[dl.dest.relative_to(paths.raw).as_posix()] = {"sha256": sha, "source": dl.url}
        write_manifest(paths.raw_manifest, manifest)  # save progress after every file


def cmd_verify(cfg: WorldConfig, paths: DataPaths, args: argparse.Namespace) -> int:
    from .fetch.lantmateriet import expected_dtm_tiles, verify_manifest

    ok = True
    missing = [n for n in expected_dtm_tiles(cfg.bbox) if not (paths.dtm / f"{n}.tif").exists()]
    if missing:
        ok = False
        print(f"Missing Markhöjdmodell tiles in {paths.dtm}: {', '.join(missing)}")
    if not list(paths.osm.glob("*.osm.pbf")):
        ok = False
        print(f"No OpenStreetMap extract (*.osm.pbf) in {paths.osm}")
    if paths.raw_manifest.exists():
        bad = verify_manifest(paths.raw_manifest)
        if bad:
            ok = False
            print(f"Checksum mismatch or missing: {', '.join(bad)}")
    else:
        print("No manifest yet (files were not fetched with `fjallen-pipeline fetch`).")
    print("Raw data OK." if ok else "Raw data incomplete.")
    return 0 if ok else 1


def cmd_synth(cfg: WorldConfig, paths: DataPaths, args: argparse.Namespace) -> int:
    """Export synthetic test terrain (for developing the game without real data)."""
    import time

    from .config import BBox
    from .terrain.export import export_terrain
    from .terrain.synthetic import make_source

    if args.region:
        e0, n0, e1, n1 = (float(v) for v in args.region.split(","))
        region = BBox(e0, e1, n0, n1)
    else:
        e, n = cfg.landmarks["hogfjallshotellet"]
        half = args.size_km * 500.0
        region = BBox(e - half, e + half, n - half, n + half)
    print(
        f"Synthetic terrain for E {region.min_e:.0f}-{region.max_e:.0f}, "
        f"N {region.min_n:.0f}-{region.max_n:.0f} -> {paths.build / 'terrain'}"
    )
    t0 = time.perf_counter()
    m = export_terrain(
        cfg,
        make_source(cfg),
        paths.build,
        region,
        source_name="synthetic",
        progress=lambda msg: print(" ", msg, flush=True),
    )
    n_tiles = sum(len(lv["tiles"]) for lv in m["levels"])
    print(f"Wrote {n_tiles} tiles in {time.perf_counter() - t0:.1f} s")
    return 0


def _load_json(path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fjallen-pipeline")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="Path to world.toml")
    parser.add_argument("--data-dir", help="Data directory (default: $FJALLEN_DATA_DIR or ./data)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("info", help="Print the world definition and tile grid").set_defaults(
        func=cmd_info
    )
    sub.add_parser("tiles", help="List the Lantmäteriet tiles needed").set_defaults(func=cmd_tiles)
    fetch = sub.add_parser("fetch", help="Download raw data (default: dtm and osm)")
    fetch.add_argument(
        "--only",
        action="append",
        choices=["dtm", "ortho", "osm"],
        help="Fetch only this source (repeatable)",
    )
    fetch.set_defaults(func=cmd_fetch)
    synth = sub.add_parser("synth", help="Export synthetic test terrain (no real data)")
    synth.add_argument(
        "--size-km",
        type=float,
        default=8.0,
        help="Square region around Högfjällshotellet (default 8 km)",
    )
    synth.add_argument("--region", help="E0,N0,E1,N1 in SWEREF 99 TM (overrides --size-km)")
    synth.set_defaults(func=cmd_synth)
    sub.add_parser("verify", help="Check that all raw data is present and intact").set_defaults(
        func=cmd_verify
    )
    args = parser.parse_args(argv)
    cfg = load_config(args.config)
    paths = DataPaths.resolve(args.data_dir)
    return args.func(cfg, paths, args)


if __name__ == "__main__":
    sys.exit(main())
