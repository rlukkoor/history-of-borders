# History of Borders

A time slider from 3400 BC to today that shows every polity's territory year by year. Scrub or press play to watch empires grow and fall, click any territory for its dates, size over time and links.

Live: https://history-of-borders.lunar-lab.workers.dev

## How it works

* `public/index.html` is the whole site: MapLibre GL renders vector tiles from a single PMTiles file, and the time slider filters features by their `from` and `to` years on the GPU, so scrubbing stays smooth.
* `tools/build.py` turns the Cliopatria GeoJSON into `borders.pmtiles` (polities, labels, land, lakes, rivers) and `index.json` (one record per polity). It repairs invalid geometry, colors neighboring polities differently, and gives members of an empire their empire's color.
* `tools/corrections.json` holds local fixes on top of Cliopatria: polities it drops too early (Czechoslovakia after 1968, Liechtenstein after 1814), missing microstates and island nations, and search aliases (Estado Novo is Portugal). Each fix is carved out of whatever else covers that land and is flagged in the info panel.
* Each build also writes `tools/dist/gaps.csv`, every polity that vanishes and returns plus what covers its land meanwhile, as a checklist for finding more fixes.
* Data is hosted on R2 under `borders/v2/`, not in this repo. Change `DATA_BASE` in `index.html` when you publish a new version folder.

## Rebuilding the data

```bash
brew install tippecanoe
pip3 install shapely
python3 tools/build.py          # downloads sources into tools/cache, writes tools/dist
```

Then upload `tools/dist/borders.pmtiles` and `tools/dist/index.json` to a new R2 folder (`borders/v2/`, etc.) and update `DATA_BASE`.

Test against local data with `?data=` pointing at any server that supports range requests, for example `npx http-server tools/dist -p 8090 --cors` and `index.html?data=http://localhost:8090/`.

## Credits

* Borders: [Cliopatria](https://github.com/Seshat-Global-History-Databank/cliopatria), Seshat Global History Databank, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Geometry simplified and repaired for display, with the changes listed in `tools/corrections.json`. Paper: [doi.org/10.1038/s41597-025-04516-9](https://doi.org/10.1038/s41597-025-04516-9)
* Land, lakes and rivers: [Natural Earth](https://www.naturalearthdata.com) (public domain)
* Fonts: Noto Sans glyphs via [Protomaps basemaps-assets](https://github.com/protomaps/basemaps-assets)
