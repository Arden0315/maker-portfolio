# FRTA Route 41 Flex-Route Analysis

Estimates how many minutes each candidate flex stop would add to a trip on
FRTA Route 41 (Franklin County, Massachusetts).

The script snaps the existing stops and the candidate stops to the road
network, plans the cheapest route with intersection delays and U-turn
penalties, inserts each flex stop where it costs the least, and ranks the
candidates by added time.

## Run

```
pip install -r requirements.txt
python Rt41_Flex_Uturn_Intersection.py
```

Add `--show` to open each map in a window as well. Tested with Python 3.14 and
OSMnx 2.2.0.

## Data

| Path | Content |
|---|---|
| `data/franklin_county_network.graphml` | Road network. The same file zipped as `data/franklin_county_network.zip` also works. |
| `data/frta-ma-us-2/` | Unzipped FRTA GTFS feed (`stops.txt`, `stop_times.txt`, `trips.txt`, `routes.txt`) |

If the road network is missing, the script builds it from OpenStreetMap. A new
network or a newer GTFS feed can change the results slightly.

## Output

The ranking is printed, and the maps are saved in `output/`:

- `route_41_baseline.png`: current route
- `route_41_flex_candidates.png`: all candidate stops
- `route_41_flex_all_stops.png`: one large figure with a map for every flex stop
- `route_41_flex_<stop name>.png`: a separate map for each flex stop

Speeds, delays, penalties and candidate stops are set at the top of the script.

## Data sources

- Road network: © OpenStreetMap contributors, available under the
  [Open Database License](https://www.openstreetmap.org/copyright)
- Stops and schedules: Franklin Regional Transit Authority (FRTA) GTFS feed
