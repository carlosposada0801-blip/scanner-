# Lakeland Hills (Roblox)

A Roblox game where you walk around the Lakeland Hills neighborhood in Auburn, Washington.
The streets, houses, parks, schools, ponds and hills come from real map data.

- **Streets**: every street, trail and path, laid on the real hills. A green street sign at the top
  of your screen shows which street you're on, like Lakeland Hills Way SE or Evergreen Way SE.
- **Houses and buildings**: about 4,500 buildings with their real footprints and simple roofs.
- **Hills**: real ground heights, from the White River valley up onto the plateau (about 186 m of climb).
- **Parks and schools**: signs at Lakeland Hills Park, Sunset Park, Lakeland Hills Elementary and others.
- **Woods and water**: evergreens in the wooded ravines, plus ponds and the river.

The map covers about 3 × 3 km around the center of Lakeland Hills.

## Play it

1. Install [Roblox Studio](https://create.roblox.com/).
2. Download `LakelandHills.rbxl` from this repository and open it in Studio.
3. Press **Play**. The neighborhood builds itself while a loading screen shows. That takes up to a minute.
4. To let friends play, use **File → Publish to Roblox**.

## How it's made

| Part | What it does |
| --- | --- |
| `tools/build_map.py` | Downloads the map data and writes `src/ServerStorage/MapData.json` |
| `tools/overture.py` | Reads streets, buildings, land and water from Overture Maps |
| `src/ServerScriptService/MapBuilder.server.luau` | Builds the terrain, streets, houses, trees and signs when the game starts |
| `src/StarterPlayer/StarterPlayerScripts/StreetName.client.luau` | The street-name sign at the top of the screen |
| `src/ReplicatedFirst/LoadingScreen.client.luau` | The loading screen |
| `default.project.json` | [Rojo](https://rojo.space/) project that puts it all into a Roblox place |

### Rebuild the map data

You need Python 3 and `pip install pillow pyarrow shapely`.

```sh
python3 tools/build_map.py                          # default area and size
python3 tools/build_map.py --studs-per-meter 2.5    # make everything bigger
python3 tools/build_map.py --bbox 47.242,-122.235,47.270,-122.193   # south,west,north,east
```

Downloads are cached in `tools/cache/`, so running it again with different settings is quick.

### Rebuild the place file

```sh
rojo build default.project.json -o LakelandHills.rbxl
```

To edit the scripts live while Studio is open, run `rojo serve` and connect with the Rojo Studio plugin.

## Credits

- Map data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors (ODbL), via [Overture Maps](https://overturemaps.org/).
- Elevation: Terrarium elevation tiles, from the AWS Open Data registry.
