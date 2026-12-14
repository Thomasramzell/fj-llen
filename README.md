# Fjällen

An open-world, third-person winter game set in a 1:1 recreation of the Sälen
mountains in Dalarna, Sweden, from Limedsforsen in the south to Tandådalen and
Hundfjället in the north-west. Built with Godot 4.8 and a Python data pipeline
that turns open geodata into streamable world tiles.

> Status: **milestone 1, step 3** (streamed terrain). Until the real data is
> downloaded the game runs on synthetic test terrain, which is NOT the real
> landscape. See `DECISIONS.md` for the plan's key choices and `BACKLOG.md` for ideas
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

## Getting the raw data

The world is built from Lantmäteriet's open data (CC BY 4.0) and
OpenStreetMap (ODbL). Licences and attribution: see `DATA_LICENSES.md`.

### 1. Geotorget account (once)

1. Create a personal account ("konto för privatperson") at
   https://geotorget.lantmateriet.se/geodataprodukter.
2. Filter on *Värdefulla datamängder* and apply for access to
   **Markhöjdmodell Nedladdning** (required), **Ortofoto Nedladdning** and
   **Marktäcke Nedladdning** (optional for now).
3. Copy `.env.example` to `.env` in the repository root and fill in your
   Geotorget username and password. `.env` is git-ignored; never commit it.

### 2. Download

```bash
cd pipeline
pip install -e ".[geo,dev]"
fjallen-pipeline tiles             # lists the 20 terrain tiles that will be fetched
fjallen-pipeline fetch             # terrain model + OpenStreetMap (~1-2 GB)
fjallen-pipeline fetch --only ortho   # orthophotos, once access is granted
fjallen-pipeline verify            # checks that everything is present and intact
```

Downloads are resumable: re-running `fetch` skips files that are complete.
Files land in `data/raw/` (or `$FJALLEN_DATA_DIR/raw`):

```
data/raw/
  lantmateriet/dtm/m674_38.tif ... m678_41.tif   (20 files, 10 x 10 km, 1 m)
  lantmateriet/ortho/<collection>_<id>.tif
  osm/sweden-latest.osm.pbf
  manifest.json                                    (checksums and sources)
```

### Manual download (alternative)

If the script cannot be used, download the same files yourself from
Lantmäteriet's STAC browser (collection `dtm-cog` at
https://api.lantmateriet.se/stac-hojd/v1/, log in with your Geotorget account).
`fjallen-pipeline tiles` prints the exact file names; put them in
`data/raw/lantmateriet/dtm/` with the names unchanged. Download
https://download.geofabrik.de/europe/sweden-latest.osm.pbf into `data/raw/osm/`.
Then run `fjallen-pipeline verify`.

Building the world from the raw data is documented from step 2 onwards.

## Running the game on synthetic terrain (development)

```bash
cd pipeline
fjallen-pipeline synth              # 8 x 8 km of fake fells around Högfjällshotellet (~2 min)
cd ..
godot --path game                   # F5 in the editor
```

Controls (debug camera): WASD/arrows move, Q/E down/up, hold right mouse to
look, Shift = fast, mouse wheel = base speed. F3 toggles the performance
overlay, F4 tints the terrain by level of detail. T toggles fast time
(one hour per second), `[` and `]` step the time of day by one hour.

Headless terrain test (also run in CI):

```bash
godot --headless --path game --script res://tests/terrain_test.gd
```
Third-party assets: see `ASSETS.md`.

## Conventions

* Code, comments and commit messages are in English.
* World coordinates: SWEREF 99 TM (EPSG:3006) in the pipeline; in Godot the
  origin is the centre of the world box, X = east, Y = up, -Z = north (1 unit = 1 m).
* Raw data never goes into git.
