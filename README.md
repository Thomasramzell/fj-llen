# Fjällen

An open-world, third-person winter game set in a 1:1 recreation of the Sälen
mountains in Dalarna, Sweden, from Limedsforsen in the south to Tandådalen and
Hundfjället in the north-west. Built with Godot 4.8 and a Python data pipeline
that turns open geodata into streamable world tiles.

> Status: **milestone 1, step 0** (project skeleton). The world does not exist
> yet. See `DECISIONS.md` for the plan's key choices and `BACKLOG.md` for ideas
> outside milestone 1.

## Repository layout

```
pipeline/   Python package: real-world data -> game tiles (fjallen-pipeline)
game/       Godot 4.8 project
data/       Raw and processed geodata (not in git, created by the pipeline)
tools/      Benchmarks and test drivers
```

## Requirements

| Tool | Version | Notes |
| --- | --- | --- |
| Godot | 4.8 stable (standard build, not .NET) | https://godotengine.org/download |
| Python | 3.11 or newer | |
| GDAL | 3.8 or newer | Pulled in by `rasterio` wheels on Windows/macOS/Linux |
| Disk | ~15 GB free | Raw + processed data for the whole area |
| GPU | Reference: NVIDIA RTX 4060 (8 GB) | Target is 60 fps at 1920x1080 |

## Quick start (step 0)

```bash
# Pipeline
cd pipeline
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
fjallen-pipeline info              # prints the world box and tile grid

# Game
godot --path game                  # or open game/project.godot in the editor
```

Getting the data (Lantmäteriet account, downloads) and building the world are
documented here from step 1 onwards. Data licences: see `DATA_LICENSES.md`.
Third-party assets: see `ASSETS.md`.

## Conventions

* Code, comments and commit messages are in English.
* World coordinates: SWEREF 99 TM (EPSG:3006) in the pipeline; in Godot the
  origin is the centre of the world box, X = east, Y = up, -Z = north (1 unit = 1 m).
* Raw data never goes into git.
