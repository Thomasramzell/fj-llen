"""Command-line entry point: `fjallen-pipeline <command>`."""

from __future__ import annotations

import argparse
import sys

from .config import DEFAULT_CONFIG, load_config


def cmd_info(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    b = cfg.bbox
    print(f"Bounding box (EPSG:3006): E {b.min_e:.0f}-{b.max_e:.0f}, N {b.min_n:.0f}-{b.max_n:.0f}")
    print(f"Size: {b.width_m / 1000:.1f} x {b.height_m / 1000:.1f} km")
    print(f"Tiles: {cfg.grid.cols} x {cfg.grid.rows} of {cfg.grid.tile_size_m:.0f} m")
    print(f"LOD spacings (m): {[cfg.lod_spacing_m(k) for k in range(cfg.lod_levels)]}")
    print("Landmarks (tile, world x/z):")
    for name, (e, n) in cfg.landmarks.items():
        x, _, z = cfg.sweref_to_world(e, n)
        print(f"  {name:22s} tile {cfg.grid.tile_of(e, n)}  x={x:9.1f} z={z:9.1f}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fjallen-pipeline")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="Path to world.toml")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("info", help="Print the world definition and tile grid").set_defaults(
        func=cmd_info
    )
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
