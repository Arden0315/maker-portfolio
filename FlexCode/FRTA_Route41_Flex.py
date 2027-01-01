"""
FRTA Route 41 flex-route analysis (Franklin County, Massachusetts)

Estimates how many minutes each candidate flex stop would add to a Route 41
trip. The road network comes from OpenStreetMap and the existing stops from
the FRTA GTFS feed. Routes are planned with intersection delays and U-turn
penalties, and every flex stop is inserted where it costs the least.

Usage:
    pip install -r requirements.txt
    python Rt41_Flex_Uturn_Intersection.py           # save all maps to output/
    python Rt41_Flex_Uturn_Intersection.py --show    # also open each map

Input (next to this file):
    data/franklin_county_network.graphml    road network (or the same file
                                            zipped, .zip); built from
                                            OpenStreetMap if it is missing
    data/frta-ma-us/                      unzipped FRTA GTFS feed
"""

import argparse
import heapq
import sys
import zipfile
from pathlib import Path

import osmnx as ox
import networkx as nx
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
import numpy as np
import shapely
from shapely.geometry import Point, LineString

# ---------------------------------------------------------------------------
# 1. CONFIGURATION
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
NETWORK_FILE = BASE_DIR / "data" / "franklin_county_network.graphml"
GTFS_DIR = BASE_DIR / "data" / "frta-ma-us"
OUTPUT_DIR = BASE_DIR / "output"

PLACE_NAME = "Franklin County, Massachusetts, USA"
NETWORK_TYPE = "drive_service"

HWY_SPEEDS = {
    "motorway": 100,
    "trunk": 80,
    "primary": 64,
    "secondary": 56,
    "tertiary": 48,
    "residential": 40,
    "living_street": 25,
    "service": 20,
    "unclassified": 40,
}
FALLBACK_SPEED = 40  # km/h

CURB_STOP_PENALTY_SEC = 60

# Intersection delay — OSM control-tag based
TRAFFIC_SIGNAL_DELAY_SEC = 35
STOP_SIGN_DELAY_SEC = 10
GIVE_WAY_DELAY_SEC = 5

# U-turn penalty
UTURN_PENALTY_SEC = 300
UTURN_ANGLE_THRESHOLD_DEG = 170

# The direction of a road at a junction is measured over this distance from the
# junction, so a long winding edge is not judged by its overall bearing.
TANGENT_DIST_M = 15

# A stop closer than this to an existing node reuses the node instead of
# creating a (near) zero-length edge, whose bearing would be meaningless.
MIN_SPLIT_DIST_M = 1.0

# True : the route is chosen by the same total that is reported (driving +
#        intersection delay + U-turns), so the bus may avoid a slow junction.
# False: the route is chosen by driving + U-turns only; intersection delay is
#        still added to the reported time.
DELAY_AFFECTS_ROUTING = True

METERS_PER_DEG_LAT = 111195.0

# Trip that is analysed: the TRIP_INDEX-th trip of ROUTE_ID in the GTFS feed
ROUTE_ID = 41
TRIP_INDEX = 2

FLEX_STOP_CANDIDATES = [
    {"name": "Berkshire East",              "lat": 42.621026, "lon": -72.878148},
    {"name": "Buckland South",              "lat": 42.601464, "lon": -72.742132},
    {"name": "Old Village",                 "lat": 42.598342, "lon": -72.687183},
    {"name": "Coffee Roasters",             "lat": 42.610571, "lon": -72.670794},
    {"name": "Skinner and Frank Williams",  "lat": 42.603300, "lon": -72.675894},
    {"name": "Shelburne Center",            "lat": 42.591397, "lon": -72.687838},
    {"name": "Cooper Lane",                 "lat": 42.583605, "lon": -72.707211},
    {"name": "Shelburne Forest",            "lat": 42.590351, "lon": -72.719118},
    {"name": "Shelburne Falls Pub",         "lat": 42.600767, "lon": -72.731061},
    {"name": "Buckland North",              "lat": 42.606094, "lon": -72.740853},
    {"name": "North River Road",            "lat": 42.620864, "lon": -72.751617},
    {"name": "Heathstage Terrace",          "lat": 42.620491, "lon": -72.762085},
    {"name": "East Charlemont",             "lat": 42.621172, "lon": -72.790207},
    {"name": "Avery Brook",                 "lat": 42.617869, "lon": -72.805811},
    {"name": "Burrington Road",             "lat": 42.620394, "lon": -72.835898},
    {"name": "Charlemont West",             "lat": 42.627356, "lon": -72.877895},
    # Add more here:
    # {"name": "My Street", "lat": 42.XXXX, "lon": -72.XXXX},
]


# ---------------------------------------------------------------------------
# 2. BUILD THE ROAD NETWORK
# ---------------------------------------------------------------------------

def build_network(place_name=PLACE_NAME, network_type=NETWORK_TYPE):
    """Download the road network and attach speed/travel-time attributes."""
    print(f"Downloading network for: {place_name} ...")
    G = ox.graph_from_place(place_name, network_type=network_type)
    print(f"Raw graph: {len(G.nodes)} nodes, {len(G.edges)} edges")
    G = ox.add_edge_speeds(G, hwy_speeds=HWY_SPEEDS, fallback=FALLBACK_SPEED)
    G = ox.add_edge_travel_times(G)
    G = ox.add_edge_bearings(G)
    return G


def load_network(filepath):
    """Load a saved graphml (plain or zipped) and ensure bearings are present."""
    if Path(filepath).suffix == ".zip":
        with zipfile.ZipFile(filepath) as z:
            name = next(n for n in z.namelist() if n.endswith(".graphml"))
            G = ox.load_graphml(graphml_str=z.read(name).decode("utf-8"))
    else:
        G = ox.load_graphml(filepath)
    edges = ox.graph_to_gdfs(G, nodes=False)
    if "bearing" not in edges.columns:
        print("Adding edge bearings to loaded graph...")
        G = ox.add_edge_bearings(G)
    return G


def get_network():
    """Load the saved road network, or build and save it if there is none."""
    zipped = NETWORK_FILE.with_suffix(".zip")
    if not NETWORK_FILE.exists() and zipped.exists():
        return load_network(zipped)
    if not NETWORK_FILE.exists():
        print(f"{NETWORK_FILE.name} not found; building it from OpenStreetMap.\n"
              "NOTE: OpenStreetMap changes over time, so results can differ "
              "slightly from those of a saved network.")
        ox.settings.cache_folder = BASE_DIR / "cache"
        NETWORK_FILE.parent.mkdir(parents=True, exist_ok=True)
        ox.save_graphml(build_network(), NETWORK_FILE)
    return load_network(NETWORK_FILE)


def inspect_speeds(G):
    """Sanity-check what speeds actually got applied, by highway type."""
    edges = ox.graph_to_gdfs(G, nodes=False)
    edges["highway_clean"] = edges["highway"].apply(
        lambda h: h[0] if isinstance(h, list) else h
    )
    summary = (
        edges.groupby("highway_clean")["speed_kph"]
        .agg(["mean", "min", "max", "count"])
        .sort_values("count", ascending=False)
    )
    print("\nSpeed (km/h) by highway type:")
    print(summary)
    return edges


# ---------------------------------------------------------------------------
# 3. EDGE-BASED STOP SNAPPING  (replaces nearest_nodes intersection snapping)
# ---------------------------------------------------------------------------

def _to_metric(geom, lat):
    """Shrink longitudes by cos(lat) so planar distances are proportional to metres."""
    k = np.cos(np.radians(lat))
    return shapely.transform(geom, lambda xy: xy * [k, 1.0])


def _from_metric(geom, lat):
    """Inverse of _to_metric."""
    k = np.cos(np.radians(lat))
    return shapely.transform(geom, lambda xy: xy / [k, 1.0])


def _edge_geometry(G, u, v, data):
    """Geometry of edge u -> v; a straight line if OSMnx stored none."""
    geom = data.get("geometry")
    if geom is None:
        geom = LineString([
            (G.nodes[u]["x"], G.nodes[u]["y"]),
            (G.nodes[v]["x"], G.nodes[v]["y"]),
        ])
    return geom


def _split_geom_at_point(geom, proj_dist, actual_lon, actual_lat):
    """
    Split a LineString geometry at a projected distance along it.
    Returns (geom_start_to_pt, geom_pt_to_end).
    """
    coords = list(geom.coords)
    cumulative = 0.0
    split_idx = len(coords) - 1

    for i in range(len(coords) - 1):
        seg_len = LineString([coords[i], coords[i + 1]]).length
        if cumulative + seg_len >= proj_dist - 1e-9:
            split_idx = i
            break
        cumulative += seg_len

    head = coords[:split_idx + 1] + [(actual_lon, actual_lat)]
    tail = [(actual_lon, actual_lat)] + coords[split_idx + 1:]

    # Guard: ensure at least 2 points in each sub-geometry
    if len(head) < 2:
        head = [(geom.coords[0][0], geom.coords[0][1]), (actual_lon, actual_lat)]
    if len(tail) < 2:
        tail = [(actual_lon, actual_lat), (geom.coords[-1][0], geom.coords[-1][1])]

    return LineString(head), LineString(tail)


def _reverse_twin_key(G, u, v, key):
    """
    Key of the edge v -> u that is the same street as (u, v, key), or None if
    the street is one-way. Matched by geometry: OSMnx numbers parallel edges
    independently per direction, so equal keys need not mean the same street.
    """
    geom = _edge_geometry(G, u, v, G.edges[u, v, key])
    for k, data in (G.get_edge_data(v, u) or {}).items():
        if u == v and k == key:
            continue
        if geom.hausdorff_distance(_edge_geometry(G, v, u, data)) < 1e-5:  # ~1 m
            return k
    return None


def _split_edge(G, u, v, key, fraction, new_node_id=None):
    """
    Split edge (u, v, key), and the opposite direction of the same street if
    there is one, at `fraction` of its length. Edge attributes are inherited:
      - length and travel_time are split proportionally to the fraction
      - speed_kph, highway, and other attributes are copied unchanged
      - bearing is recomputed from the sub-edge geometry endpoints
      - geometry is split at the new node

    The node is tagged with is_snap_node=True so it can be identified later
    (e.g. excluded from intersection delay calculations).
    """
    if new_node_id is None:
        new_node_id = max(G.nodes) + 1

    lat0 = G.nodes[u]["y"]
    geom_m = _to_metric(_edge_geometry(G, u, v, G.edges[u, v, key]), lat0)
    proj_dist = fraction * geom_m.length
    pt_m = geom_m.interpolate(proj_dist)
    geom_head, geom_tail = (
        _from_metric(g, lat0)
        for g in _split_geom_at_point(geom_m, proj_dist, pt_m.x, pt_m.y)
    )
    actual_lon, actual_lat = geom_tail.coords[0]

    # Add the new node
    G.add_node(new_node_id,
               x=actual_lon,
               y=actual_lat,
               street_count=2,
               is_snap_node=True)

    def _bearing_from_geom(g):
        """Bearing of a LineString from its first to last coordinate."""
        c = list(g.coords)
        return float(ox.bearing.calculate_bearing(c[0][1], c[0][0], c[-1][1], c[-1][0]))

    def _sub_attrs(orig, frac, sub_geom):
        attrs = dict(orig)
        attrs["length"]      = orig.get("length", 0.0) * frac
        attrs["travel_time"] = orig.get("travel_time", 0.0) * frac
        attrs["geometry"]    = sub_geom
        attrs["bearing"]     = _bearing_from_geom(sub_geom)
        return attrs

    twin = _reverse_twin_key(G, u, v, key)

    # Forward direction: u -> new -> v
    orig = dict(G.edges[u, v, key])
    G.remove_edge(u, v, key)
    G.add_edge(u, new_node_id, **_sub_attrs(orig, fraction,       geom_head))
    G.add_edge(new_node_id, v, **_sub_attrs(orig, 1.0 - fraction, geom_tail))

    # Reverse direction: v -> new -> u
    if twin is not None:
        orig = dict(G.edges[v, u, twin])
        G.remove_edge(v, u, twin)
        G.add_edge(v, new_node_id,
                   **_sub_attrs(orig, 1.0 - fraction, geom_tail.reverse()))
        G.add_edge(new_node_id, u,
                   **_sub_attrs(orig, fraction,       geom_head.reverse()))

    return new_node_id, float(actual_lon), float(actual_lat)


def split_parallel_edges(G):
    """
    Add a midpoint node to every parallel edge and two to every self-loop, so
    that a list of nodes identifies exactly one sequence of streets.

    Routes here are node lists. If two different streets join A and B, the
    list [A, B, A] could be a U-turn or a harmless drive round the block.
    Call this once, before snapping any stops. Driving times do not change.
    """
    pairs = {(u, v) for u, v in G.edges() if u == v or G.number_of_edges(u, v) > 1}
    for u, v in pairs:
        if u == v:
            while G.has_edge(u, u):
                mid = _split_edge(G, u, u, next(iter(G[u][u])), 1 / 3)[0]
                # After the first cut mid -> u is the longer part (2/3) of the loop
                key = max(G[mid][u], key=lambda k: G[mid][u][k]["length"])
                _split_edge(G, mid, u, key, 0.5)
        else:
            while G.number_of_edges(u, v) > 1:
                key = max(G[u][v], key=lambda k: G[u][v][k]["length"])
                _split_edge(G, u, v, key, 0.5)
    return G


def insert_node_on_edge(G, lon, lat, u, v, key=0, new_node_id=None):
    """
    Insert a new node at the point of edge (u, v, key) closest to (lon, lat),
    splitting both directions of the street (see _split_edge). If that point is
    within MIN_SPLIT_DIST_M of u or v, the existing node is reused.

    Parameters
    ----------
    G           : OSM road network graph (modified in place)
    lon, lat    : coordinates of the new stop
    u, v, key   : edge identifiers of the street to split
    new_node_id : optional explicit ID; defaults to max(G.nodes) + 1

    Returns
    -------
    new_node_id : the OSM node ID of the inserted (or reused) node
    actual_lon  : longitude of the snapped point (on the edge)
    actual_lat  : latitude of the snapped point (on the edge)
    """
    lat0 = G.nodes[u]["y"]
    geom_m = _to_metric(_edge_geometry(G, u, v, G.edges[u, v, key]), lat0)
    proj_dist = geom_m.project(_to_metric(Point(lon, lat), lat0))

    if proj_dist * METERS_PER_DEG_LAT < MIN_SPLIT_DIST_M:
        return u, G.nodes[u]["x"], G.nodes[u]["y"]
    if (geom_m.length - proj_dist) * METERS_PER_DEG_LAT < MIN_SPLIT_DIST_M:
        return v, G.nodes[v]["x"], G.nodes[v]["y"]

    return _split_edge(G, u, v, key, proj_dist / geom_m.length, new_node_id)


def _routable_nodes(G):
    """Nodes that can all reach each other (largest strongly connected component)."""
    return set(max(nx.strongly_connected_components(G), key=len))


def _nearest_edge(G, lon, lat, routable):
    """
    Nearest edge in metres, among edges the bus can both reach and leave.

    ox.nearest_edges on an unprojected graph compares raw degrees; at 42.6 N
    that overstates east-west distances by 36% and can pick the wrong street.
    Returns (u, v, key), distance_in_metres.
    """
    geoms = ox.graph_to_gdfs(G, nodes=False)["geometry"]
    geoms = geoms[geoms.index.get_level_values(0).isin(routable)
                  & geoms.index.get_level_values(1).isin(routable)]
    dists = shapely.distance(_to_metric(geoms.to_numpy(), lat),
                             _to_metric(Point(lon, lat), lat))
    i = int(np.argmin(dists))
    u, v, key = (int(x) for x in geoms.index[i])
    return (u, v, key), float(dists[i]) * METERS_PER_DEG_LAT


def snap_stop_to_edge(G, lon, lat, verbose=False, routable=None):
    """
    Snap a single (lon, lat) point to its nearest edge, inserting a new
    node at the projected location on that edge.

    Unlike nearest_nodes (which snaps to the closest intersection), this
    places the stop exactly on the road the point is closest to —
    including mid-block locations between intersections.

    Parameters
    ----------
    G           : OSM road network graph (modified in place)
    lon, lat    : coordinates to snap
    verbose     : print snap details
    routable    : set from _routable_nodes(G), to avoid recomputing it per stop;
                  the new node is added to it

    Returns
    -------
    node_id     : the new node ID inserted into G
    actual_lon  : snapped longitude (on the edge)
    actual_lat  : snapped latitude (on the edge)
    snap_dist_m : distance in meters from the input point to the snapped location
    """
    if routable is None:
        routable = _routable_nodes(G)
    (u, v, key), _ = _nearest_edge(G, lon, lat, routable)

    node_id, actual_lon, actual_lat = insert_node_on_edge(
        G, lon, lat, u, v, key
    )
    routable.add(node_id)

    snap_dist_m = float(
        ox.distance.great_circle(lat, lon, actual_lat, actual_lon)
    )

    if verbose:
        print(f"  Snapped ({lat:.6f}, {lon:.6f}) -> node {node_id} "
              f"({actual_lat:.6f}, {actual_lon:.6f}) "
              f"on edge ({u},{v}), dist={snap_dist_m:.1f}m")

    return node_id, actual_lon, actual_lat, snap_dist_m


def snap_stops_to_graph(G, stops, max_snap_dist_m=150, verbose=True):
    """
    Snap every GTFS stop to its nearest edge (not just nearest intersection
    node), inserting a new node at the projected location on that edge.

    This replaces the old nearest_nodes approach, which could snap stops
    to intersections on a completely different road when the stop sat
    between two intersections.

    Parameters
    ----------
    G               : OSM road network graph (modified in place)
    stops           : GTFS stops DataFrame with stop_lat/stop_lon
    max_snap_dist_m : distance beyond which a snap is flagged as suspicious
    verbose         : print summary and flag outliers

    Returns
    -------
    stops DataFrame with new columns: node_id, snapped_lon, snapped_lat,
    snap_dist_m
    """
    stops = stops.copy()
    node_ids, snapped_lons, snapped_lats, snap_dists = [], [], [], []

    routable = _routable_nodes(G)
    for _, row in stops.iterrows():
        nid, slon, slat, sdist = snap_stop_to_edge(
            G, row["stop_lon"], row["stop_lat"], routable=routable
        )
        node_ids.append(nid)
        snapped_lons.append(slon)
        snapped_lats.append(slat)
        snap_dists.append(sdist)

    stops["node_id"]     = node_ids
    stops["snapped_lon"] = snapped_lons
    stops["snapped_lat"] = snapped_lats
    stops["snap_dist_m"] = snap_dists

    if verbose:
        print("Snap distance summary (meters):")
        print(stops["snap_dist_m"].describe())
        flagged = stops[stops["snap_dist_m"] > max_snap_dist_m]
        if not flagged.empty:
            print(f"\n{len(flagged)} stop(s) snapped further than {max_snap_dist_m}m — check these:")
            print(flagged[["stop_id", "stop_name", "stop_lat", "stop_lon", "snap_dist_m"]]
                  .sort_values("snap_dist_m", ascending=False)
                  .to_string())
        else:
            print(f"\nAll stops snapped within {max_snap_dist_m}m. Looks good.")

    return stops


def snap_flex_stops(G, flex_stop_list):
    """
    Snap a list of candidate flex stop locations to their nearest edges,
    inserting new nodes at the projected locations.

    flex_stop_list : list of dicts with keys 'name', 'lat', 'lon'
    Returns a DataFrame with columns: name, lat, lon, node_id,
            snapped_lon, snapped_lat, snap_dist_m
    """
    df = pd.DataFrame(flex_stop_list)
    node_ids, snapped_lons, snapped_lats, snap_dists = [], [], [], []

    routable = _routable_nodes(G)
    for _, row in df.iterrows():
        nid, slon, slat, sdist = snap_stop_to_edge(
            G, row["lon"], row["lat"], verbose=False, routable=routable
        )
        node_ids.append(nid)
        snapped_lons.append(slon)
        snapped_lats.append(slat)
        snap_dists.append(sdist)

    df["node_id"]     = node_ids
    df["snapped_lon"] = snapped_lons
    df["snapped_lat"] = snapped_lats
    df["snap_dist_m"] = snap_dists

    print("\nFlex stop snap summary:")
    print(df[["name", "lat", "lon", "snap_dist_m"]].to_string(index=False))
    return df


# ---------------------------------------------------------------------------
# 4. U-TURN AWARE ROUTING
# ---------------------------------------------------------------------------

def _fastest_edge(G, u, v):
    """Attributes of the fastest edge u -> v, or None if there is none."""
    edge_data = G.get_edge_data(u, v)
    if not edge_data:
        return None
    return min(edge_data.values(), key=lambda d: d.get("travel_time", float("inf")))


def _leaving_bearing(coords):
    """
    Bearing over the first TANGENT_DIST_M of a coordinate list (or over all of
    it if shorter). None if the line has no length.
    """
    lon0, lat0 = coords[0]
    kx = METERS_PER_DEG_LAT * np.cos(np.radians(lat0))
    x = y = travelled = 0.0
    for lon, lat in coords[1:]:
        nx_, ny_ = (lon - lon0) * kx, (lat - lat0) * METERS_PER_DEG_LAT
        seg = float(np.hypot(nx_ - x, ny_ - y))
        if travelled + seg >= TANGENT_DIST_M:
            t = (TANGENT_DIST_M - travelled) / seg
            x, y = x + t * (nx_ - x), y + t * (ny_ - y)
            break
        travelled += seg
        x, y = nx_, ny_
    if np.hypot(x, y) < 0.01:
        return None
    return float(np.degrees(np.arctan2(x, y)) % 360.0)


def _edge_bearings(G, u, v):
    """(bearing when leaving u, bearing when arriving at v) of edge u -> v."""
    coords = [c[:2] for c in _edge_geometry(G, u, v, _fastest_edge(G, u, v)).coords]
    leaving  = _leaving_bearing(coords)
    backward = _leaving_bearing(coords[::-1])
    return leaving, None if backward is None else (backward + 180.0) % 360.0


def _turn(G, prev, node, nxt, cache=None):
    """
    Turn made at `node` when driving prev -> node -> nxt.
    Returns (angle, incoming_bearing, outgoing_bearing); 0 = straight on,
    180 = back the way the bus came. `cache` is an optional dict of bearings.
    """
    cache = {} if cache is None else cache
    for e in ((prev, node), (node, nxt)):
        if e not in cache:
            cache[e] = _edge_bearings(G, *e)
    b_in, b_out = cache[prev, node][1], cache[node, nxt][0]

    # At a mid-block node, or where a bearing is undefined, the only possible
    # reversal is going straight back to the previous node.
    if G.nodes[node].get("is_snap_node", False) or b_in is None or b_out is None:
        return (180.0 if prev == nxt else 0.0), b_in, b_out

    diff = abs(b_out - b_in)
    return min(diff, 360.0 - diff), b_in, b_out


class TurnAwareRouter:
    """
    Exact cheapest routes through a sequence of stops, with U-turn penalties.

    Whether leaving a node is a U-turn depends on the edge the bus arrived by.
    Dijkstra over nodes keeps one label per node and forgets that edge, so it
    cannot price U-turns. Here the search state is the directed edge just
    driven, which makes every turn cost well defined and Dijkstra exact.

    The arrival edge is also carried across stops: a route is optimised as a
    whole, so turning round at a stop competes with driving round the block,
    and with reaching that stop from the other side in the first place.

    Results are cached, so build a new router after changing the graph.
    """

    def __init__(self, G,
                 uturn_penalty=UTURN_PENALTY_SEC,
                 uturn_threshold=UTURN_ANGLE_THRESHOLD_DEG,
                 traffic_signal_delay=TRAFFIC_SIGNAL_DELAY_SEC,
                 stop_sign_delay=STOP_SIGN_DELAY_SEC,
                 give_way_delay=GIVE_WAY_DELAY_SEC):
        self.G = G
        self.uturn_penalty = uturn_penalty
        self.uturn_threshold = uturn_threshold
        self.node_delay = {
            n: _control_delay(d, traffic_signal_delay, stop_sign_delay, give_way_delay)
            if DELAY_AFFECTS_ROUTING else 0
            for n, d in G.nodes(data=True)
        }
        self.edges = list(dict.fromkeys(G.edges()))
        self.out_edges = {n: [] for n in G.nodes}
        self.in_edges  = {n: [] for n in G.nodes}
        self.drive = []     # driving time of the edge + delay at its end node
        for i, (u, v) in enumerate(self.edges):
            self.out_edges[u].append(i)
            self.in_edges[v].append(i)
            self.drive.append(_fastest_edge(G, u, v).get("travel_time", float("inf"))
                              + self.node_delay[v])
        self._bearings = {}
        self._next = [None] * len(self.edges)
        self._trees = {}

    def _step(self, e, f):
        """Cost of driving edge f right after edge e (e=None: start of the trip)."""
        if e is None:
            return self.drive[f]
        angle = _turn(self.G, *self.edges[e], self.edges[f][1], self._bearings)[0]
        return self.drive[f] + (self.uturn_penalty if angle >= self.uturn_threshold else 0.0)

    def _tree(self, first):
        """Dijkstra over edges: (costs, predecessors) of all edges after driving `first`."""
        if first not in self._trees:
            inf = float("inf")
            dist = [inf] * len(self.edges)
            prev = [-1] * len(self.edges)
            dist[first] = 0.0
            heap = [(0.0, first)]
            while heap:
                d, e = heapq.heappop(heap)
                if d > dist[e]:
                    continue
                if self._next[e] is None:
                    self._next[e] = [(f, self._step(e, f))
                                     for f in self.out_edges[self.edges[e][1]]]
                for f, step in self._next[e]:
                    if d + step < dist[f]:
                        dist[f] = d + step
                        prev[f] = e
                        heapq.heappush(heap, (dist[f], f))
            self._trees[first] = (np.array(dist), np.array(prev))
        return self._trees[first]

    def _nodes_between(self, first, last):
        """Nodes from the end of edge `first` to the end of edge `last`."""
        prev = self._tree(first)[1]
        nodes = [self.edges[last][1]]
        while last != first:
            last = int(prev[last])
            nodes.append(self.edges[last][1])
        return nodes[::-1]

    def plan(self, stop_nodes):
        """
        Cheapest route serving stop_nodes in order.

        Returns (cost_sec, route_nodes), or None if some stop is unreachable.
        The cost covers driving, U-turns (mid-path and at stops) and, if
        DELAY_AFFECTS_ROUTING, intersection delay; it excludes dwell time.
        """
        # One layer per stop: {arrival edge: (cost, arrival edge at the
        # previous stop, first edge driven from the previous stop)}
        layers = [{None: (self.node_delay[stop_nodes[0]], None, None)}]
        for a, b in zip(stop_nodes, stop_nodes[1:]):
            here = layers[-1]
            if a == b:
                layers.append({e: (c[0], e, None) for e, c in here.items()})
                continue
            layer = {}
            for first in self.out_edges[a]:
                cost, arrival = min(
                    ((c[0] + self._step(e, first), e) for e, c in here.items()),
                    key=lambda x: x[0],
                )
                costs = self._tree(first)[0]
                for last in self.in_edges[b]:
                    total = cost + float(costs[last])
                    if total < layer.get(last, (float("inf"),))[0]:
                        layer[last] = (total, arrival, first)
            if not layer:
                return None
            layers.append(layer)

        last = min(layers[-1], key=lambda e: layers[-1][e][0])
        cost = layers[-1][last][0]
        legs = []
        for layer in reversed(layers[1:]):
            _, arrival, first = layer[last]
            legs.append([] if first is None else self._nodes_between(first, last))
            last = arrival
        return cost, [stop_nodes[0]] + [n for leg in reversed(legs) for n in leg]


def path_travel_time_with_penalty(G, path,
                                   uturn_penalty=UTURN_PENALTY_SEC,
                                   uturn_threshold=UTURN_ANGLE_THRESHOLD_DEG):
    """
    Driving time along a path plus the penalty of every U-turn inside it,
    using the same U-turn test as the router. Returns float('inf') if any
    edge is missing.
    """
    total = 0.0
    for i in range(len(path) - 1):
        u, v = path[i], path[i + 1]
        edge = _fastest_edge(G, u, v)
        if edge is None:
            return float("inf")
        total += edge.get("travel_time", float("inf"))
        if i > 0 and _turn(G, path[i - 1], u, v)[0] >= uturn_threshold:
            total += uturn_penalty
    return total


def _stop_positions(route_nodes, stop_nodes):
    """
    Index in route_nodes at which each stop is served: its first occurrence at
    or after the previous stop. (The bus may pass a later stop beforehand.)
    """
    positions, pos = [], 0
    for stop in stop_nodes:
        pos = route_nodes.index(stop, pos)
        positions.append(pos)
    return positions


# ---------------------------------------------------------------------------
# 5. GTFS LOADING
# ---------------------------------------------------------------------------

def load_gtfs(gtfs_dir):
    """Load GTFS files into DataFrames, normalizing IDs to avoid mismatches."""
    stops      = pd.read_csv(f"{gtfs_dir}/stops.txt")
    stop_times = pd.read_csv(f"{gtfs_dir}/stop_times.txt")
    trips      = pd.read_csv(f"{gtfs_dir}/trips.txt")
    routes     = pd.read_csv(f"{gtfs_dir}/routes.txt")

    for df in [stops, stop_times, trips, routes]:
        for col in ["route_id", "trip_id", "stop_id"]:
            if col in df.columns:
                df[col] = df[col].astype(str).str.strip()

    try:
        shapes = pd.read_csv(f"{gtfs_dir}/shapes.txt")
        shapes["shape_id"] = shapes["shape_id"].astype(str).str.strip()
    except FileNotFoundError:
        shapes = None
        print("No shapes.txt found — will use stop-to-stop shortest paths instead.")

    return stops, stop_times, trips, routes, shapes


def gtfs_trip_time(stop_times, trip_id):
    """
    Total scheduled trip time (seconds) from GTFS arrival/departure times.
    Handles times past midnight (>24:00:00) correctly.
    """
    trip_stops = stop_times[stop_times["trip_id"] == trip_id].sort_values("stop_sequence")
    if trip_stops.empty:
        raise ValueError(f"No stop_times found for trip_id '{trip_id}'")

    def to_seconds(time_str):
        h, m, s = map(int, str(time_str).split(":"))
        return h * 3600 + m * 60 + s

    start_sec = to_seconds(trip_stops.iloc[0]["departure_time"])
    end_sec   = to_seconds(trip_stops.iloc[-1]["arrival_time"])

    return {
        "trip_id":   trip_id,
        "total_sec": end_sec - start_sec,
        "total_min": (end_sec - start_sec) / 60,
        "num_stops": len(trip_stops),
    }


# ---------------------------------------------------------------------------
# 6. ROUTE PATH BUILDING & TRIP TIME
# ---------------------------------------------------------------------------

def build_route_path(G, stops_snapped, stop_times, trips, route_id, trip_index=0,
                     uturn_penalty=UTURN_PENALTY_SEC,
                     uturn_threshold=UTURN_ANGLE_THRESHOLD_DEG):
    """
    Reconstruct a route's full node path through the graph: the cheapest drive
    that serves all stops in order, U-turns at the stops included.

    Returns
    -------
    route_nodes : list of OSM node IDs forming the full path
    stop_nodes  : ordered list of just the snapped stop nodes that are served
    trip_id     : the trip_id used (needed for gtfs_trip_time)
    """
    route_trips = trips[trips["route_id"] == str(route_id)]
    if route_trips.empty:
        raise ValueError(f"No trips found for route_id '{route_id}'")

    trip_id = route_trips.iloc[trip_index]["trip_id"]
    trip_stops = (
        stop_times[stop_times["trip_id"] == trip_id]
        .sort_values("stop_sequence")["stop_id"]
        .tolist()
    )

    stop_node_map = stops_snapped.set_index("stop_id")["node_id"].to_dict()
    snapped_nodes = [stop_node_map[s] for s in trip_stops if s in stop_node_map]

    router = TurnAwareRouter(G, uturn_penalty, uturn_threshold)

    # Leave out unreachable stops, so that the path has no gaps
    stop_nodes = snapped_nodes[:1]
    for node in snapped_nodes[1:]:
        if router.plan([stop_nodes[-1], node]) is None:
            print(f"  Warning: no path between stop nodes {stop_nodes[-1]} "
                  f"and {node}, skipping.")
            continue
        stop_nodes.append(node)

    _, route_nodes = router.plan(stop_nodes)
    return route_nodes, stop_nodes, trip_id


def route_path_trip_time(G, route_nodes, stop_nodes,
                          uturn_penalty=UTURN_PENALTY_SEC,
                          uturn_threshold=UTURN_ANGLE_THRESHOLD_DEG):
    """
    Driving time (seconds) of the given route, stop to stop, including the
    penalty of U-turns made between stops. U-turns made at a stop are counted
    by detect_stop_uturns.
    """
    positions = _stop_positions(route_nodes, stop_nodes)
    segment_times = [
        path_travel_time_with_penalty(
            G, route_nodes[p:q + 1], uturn_penalty, uturn_threshold
        )
        for p, q in zip(positions, positions[1:])
    ]
    return {
        "total_sec": sum(segment_times),
        "total_min": sum(segment_times) / 60,
        "num_segments": len(segment_times),
        "segment_times_sec": segment_times,
    }


# ---------------------------------------------------------------------------
# 7. INTERSECTION DELAY  (OSM control-tag based)
# ---------------------------------------------------------------------------

def _control_delay(node_data, traffic_signal_delay, stop_sign_delay, give_way_delay):
    """
    Delay (seconds) at one node from its OSM highway tag. Zero for the nodes
    we inserted (is_snap_node=True): they are not real intersections.
    """
    if node_data.get("is_snap_node", False):
        return 0
    ctrl = node_data.get("highway")
    if isinstance(ctrl, list):
        ctrl = ctrl[0]
    return {
        "traffic_signals": traffic_signal_delay,
        "stop":            stop_sign_delay,
        "give_way":        give_way_delay,
    }.get(ctrl, 0)


def estimate_intersection_delay(
    G, route_nodes,
    traffic_signal_delay=TRAFFIC_SIGNAL_DELAY_SEC,
    stop_sign_delay=STOP_SIGN_DELAY_SEC,
    give_way_delay=GIVE_WAY_DELAY_SEC,
):
    """
    Estimate added seconds for controlled intersections along a path,
    using OSM node highway tags. Skips snap nodes (is_snap_node=True)
    since they are synthetic midpoints, not real intersections.
    """
    delays = []
    for node in route_nodes:
        delay = _control_delay(G.nodes[node], traffic_signal_delay,
                               stop_sign_delay, give_way_delay)
        if delay > 0:
            delays.append((node, delay))

    return sum(d for _, d in delays), delays


# ---------------------------------------------------------------------------
# 8. STOP-LEVEL U-TURN DETECTION
# ---------------------------------------------------------------------------

def detect_stop_uturns(G, route_nodes, stop_nodes,
                        uturn_threshold=UTURN_ANGLE_THRESHOLD_DEG,
                        uturn_penalty=UTURN_PENALTY_SEC):
    """
    Check each stop node for a U-turn immediately after stopping, at the
    position in route_nodes where the stop is actually served.
    """
    stop_uturn_report = []
    checked = set()

    for stop_idx, pos in enumerate(_stop_positions(route_nodes, stop_nodes)):
        # Two consecutive stops on one node share a single departure
        if pos in checked or pos == 0 or pos >= len(route_nodes) - 1:
            continue
        checked.add(pos)

        turn_angle, b_in, b_out = _turn(
            G, route_nodes[pos - 1], route_nodes[pos], route_nodes[pos + 1]
        )
        if turn_angle >= uturn_threshold:
            stop_uturn_report.append({
                "stop_node":        route_nodes[pos],
                "stop_index":       stop_idx,
                "incoming_bearing": b_in,
                "outgoing_bearing": b_out,
                "turn_angle":       turn_angle,
                "penalty_sec":      uturn_penalty,
            })

    return len(stop_uturn_report) * uturn_penalty, stop_uturn_report


# ---------------------------------------------------------------------------
# 9. ADJUSTED TRIP TIME & COMPARISON
# ---------------------------------------------------------------------------

def adjusted_trip_time(
    G, route_nodes, stop_nodes,
    stop_penalty_sec=CURB_STOP_PENALTY_SEC,
    traffic_signal_delay=TRAFFIC_SIGNAL_DELAY_SEC,
    stop_sign_delay=STOP_SIGN_DELAY_SEC,
    give_way_delay=GIVE_WAY_DELAY_SEC,
    uturn_penalty=UTURN_PENALTY_SEC,
    uturn_threshold=UTURN_ANGLE_THRESHOLD_DEG,
):
    """
    Full adjusted trip time:
        raw OSM travel time (including mid-path U-turn penalties)
      + per-stop dwell penalty
      + OSM-tag-based intersection delay
      + post-stop U-turn penalties
    """
    base = route_path_trip_time(G, route_nodes, stop_nodes,
                                 uturn_penalty=uturn_penalty,
                                 uturn_threshold=uturn_threshold)

    intersection_delay_sec, delay_points = estimate_intersection_delay(
        G, route_nodes,
        traffic_signal_delay=traffic_signal_delay,
        stop_sign_delay=stop_sign_delay,
        give_way_delay=give_way_delay,
    )

    dwell_sec = len(stop_nodes) * stop_penalty_sec

    stop_uturn_sec, stop_uturn_report = detect_stop_uturns(
        G, route_nodes, stop_nodes,
        uturn_threshold=uturn_threshold,
        uturn_penalty=uturn_penalty,
    )

    if stop_uturn_report:
        print(f"  ⚠ {len(stop_uturn_report)} post-stop U-turn(s) detected "
              f"(+{stop_uturn_sec / 60:.1f} min):")
        for r in stop_uturn_report:
            print(f"    Stop index {r['stop_index']} (node {r['stop_node']}): "
                  f"{r['turn_angle']:.0f}°")

    signal_count = sum(1 for _, d in delay_points if d == traffic_signal_delay)
    stop_count   = sum(1 for _, d in delay_points if d == stop_sign_delay)
    give_count   = sum(1 for _, d in delay_points if d == give_way_delay)

    total_sec = (base["total_sec"] + intersection_delay_sec
                 + dwell_sec + stop_uturn_sec)

    return {
        "raw_network_sec":        base["total_sec"],
        "intersection_delay_sec": intersection_delay_sec,
        "num_signals":            signal_count,
        "num_stop_signs":         stop_count,
        "num_give_ways":          give_count,
        "dwell_sec":              dwell_sec,
        "stop_uturn_sec":         stop_uturn_sec,
        "num_stop_uturns":        len(stop_uturn_report),
        "total_sec":              total_sec,
        "total_min":              total_sec / 60,
    }


def compare_trip_times(gtfs_time, network_time):
    """Print a detailed comparison between GTFS scheduled and OSM-computed time."""
    diff_sec = network_time["total_sec"] - gtfs_time["total_sec"]
    pct_diff = (diff_sec / gtfs_time["total_sec"]) * 100
    print(f"\n--- Trip Time Comparison ---")
    print(f"GTFS scheduled:         {gtfs_time['total_min']:.1f} min")
    print(f"Raw OSM travel time:    {network_time['raw_network_sec'] / 60:.1f} min "
          f"(incl. mid-path U-turn costs)")
    print(f"Intersection delay:     {network_time['intersection_delay_sec'] / 60:.1f} min "
          f"({network_time['num_signals']} signals, "
          f"{network_time['num_stop_signs']} stop signs, "
          f"{network_time['num_give_ways']} yields)")
    print(f"Stop dwell:             {network_time['dwell_sec'] / 60:.1f} min")
    print(f"Post-stop U-turns:      {network_time['stop_uturn_sec'] / 60:.1f} min "
          f"({network_time['num_stop_uturns']} detected)")
    print(f"OSM total (adjusted):   {network_time['total_min']:.1f} min")
    print(f"Difference:             {diff_sec / 60:+.1f} min ({pct_diff:+.1f}%)")
    if abs(pct_diff) > 20:
        print("  ⚠ Large discrepancy — consider adjusting HWY_SPEEDS or delay constants.")


# ---------------------------------------------------------------------------
# 10. FLEX STOP SYSTEM
# ---------------------------------------------------------------------------

RESULT_COLUMNS = [
    "name", "insert_after_stop", "baseline_min", "flex_min", "added_sec",
    "added_min", "stop_uturns", "new_stop_nodes", "new_route_nodes",
]


def insertion_costs(router, stop_nodes, flex_node):
    """
    Cost of the whole route with flex_node inserted after stop i, for every i
    (float('inf') where it cannot be routed). The whole route is re-planned
    each time, because serving the flex stop can change the direction in which
    the bus reaches the next stop, and so the turns it needs there.
    """
    plans = [
        router.plan(stop_nodes[:i + 1] + [flex_node] + stop_nodes[i + 1:])
        for i in range(len(stop_nodes) - 1)
    ]
    return [float("inf") if p is None else p[0] for p in plans]


def best_insertion_index(router, stop_nodes, flex_node):
    """
    Find the insertion point that minimises the total route cost (driving,
    U-turns between and at stops, intersection delay). Returns None if the
    flex stop cannot be served at all.
    """
    best_idx, best_cost = None, float("inf")
    for i, cost in enumerate(insertion_costs(router, stop_nodes, flex_node)):
        if cost < best_cost - 1e-6:
            best_idx, best_cost = i, cost
    return best_idx


def evaluate_flex_stops(
    G, route_nodes, stop_nodes,
    flex_stops_df,
    stop_penalty_sec=CURB_STOP_PENALTY_SEC,
    traffic_signal_delay=TRAFFIC_SIGNAL_DELAY_SEC,
    stop_sign_delay=STOP_SIGN_DELAY_SEC,
    give_way_delay=GIVE_WAY_DELAY_SEC,
    uturn_penalty=UTURN_PENALTY_SEC,
    uturn_threshold=UTURN_ANGLE_THRESHOLD_DEG,
):
    """
    Evaluate each candidate flex stop against the baseline route.
    Insertion point chosen by minimum total route cost. U-turn penalties
    included throughout. Returns DataFrame ranked by added_min.
    """
    router = TurnAwareRouter(G, uturn_penalty, uturn_threshold,
                             traffic_signal_delay, stop_sign_delay, give_way_delay)
    baseline = adjusted_trip_time(
        G, route_nodes, stop_nodes,
        stop_penalty_sec=stop_penalty_sec,
        traffic_signal_delay=traffic_signal_delay,
        stop_sign_delay=stop_sign_delay,
        give_way_delay=give_way_delay,
        uturn_penalty=uturn_penalty,
        uturn_threshold=uturn_threshold,
    )
    print(f"\nBaseline trip time: {baseline['total_min']:.1f} min "
          f"(incl. {baseline['num_stop_uturns']} post-stop U-turn(s))")

    rows = []
    for _, flex in flex_stops_df.iterrows():
        flex_node = flex["node_id"]
        name = flex["name"]

        insert_idx = best_insertion_index(router, stop_nodes, flex_node)
        if insert_idx is None:
            print(f"  {name}: could not build route, skipping.")
            continue

        new_stop_nodes = (
            stop_nodes[:insert_idx + 1] + [flex_node] + stop_nodes[insert_idx + 1:]
        )
        _, new_route_nodes = router.plan(new_stop_nodes)

        print(f"\nEvaluating: {name} (inserting after stop index {insert_idx})")
        flex_time = adjusted_trip_time(
            G, new_route_nodes, new_stop_nodes,
            stop_penalty_sec=stop_penalty_sec,
            traffic_signal_delay=traffic_signal_delay,
            stop_sign_delay=stop_sign_delay,
            give_way_delay=give_way_delay,
            uturn_penalty=uturn_penalty,
            uturn_threshold=uturn_threshold,
        )

        added_sec = flex_time["total_sec"] - baseline["total_sec"]
        rows.append({
            "name":              name,
            "insert_after_stop": insert_idx,
            "baseline_min":      baseline["total_min"],
            "flex_min":          flex_time["total_min"],
            "added_sec":         added_sec,
            "added_min":         added_sec / 60,
            "stop_uturns":       flex_time["num_stop_uturns"],
            "new_stop_nodes":    new_stop_nodes,
            "new_route_nodes":   new_route_nodes,
        })
        print(f"  Result: +{added_sec / 60:.1f} min "
              f"({flex_time['num_stop_uturns']} post-stop U-turn(s))")

    return pd.DataFrame(rows, columns=RESULT_COLUMNS).sort_values("added_min").reset_index(drop=True), baseline


# ---------------------------------------------------------------------------
# 11. PLOTTING
# ---------------------------------------------------------------------------

def bbox_from_nodes(G, node_list, padding=0.005):
    """Bounding box (left, bottom, right, top) fitting a list of nodes."""
    xs = [G.nodes[n]["x"] for n in node_list]
    ys = [G.nodes[n]["y"] for n in node_list]
    return (min(xs)-padding, min(ys)-padding, max(xs)+padding, max(ys)+padding)


def plot_network(
    G,
    route_nodes=None,
    curb_nodes=None,
    detour_path=None,
    flex_nodes=None,
    title="Franklin County Road Network",
    figsize=(10, 10),
    bbox=None,
    save_path=None,
):
    """
    Plot the road network with optional overlays:
      - route_nodes : fixed route path (blue)
      - curb_nodes  : existing GTFS stops (green dots)
      - detour_path : a single detour path (red)
      - flex_nodes  : candidate flex stops (orange stars)
      - bbox        : (left, bottom, right, top) to zoom the view
    """
    fig, ax = ox.plot_graph(
        G, figsize=figsize, bbox=bbox,
        node_size=0, edge_color="#999999", edge_linewidth=0.5,
        bgcolor="white", show=False, close=False,
    )

    if route_nodes is not None:
        ox.plot_graph_route(G, route_nodes, route_color="#1f77b4",
            route_linewidth=3, route_alpha=0.8, orig_dest_size=0,
            ax=ax, show=False, close=False)

    if detour_path is not None:
        ox.plot_graph_route(G, detour_path, route_color="#d62728",
            route_linewidth=3, route_alpha=0.8, orig_dest_size=0,
            ax=ax, show=False, close=False)

    if curb_nodes is not None:
        xs = [G.nodes[n]["x"] for n in curb_nodes]
        ys = [G.nodes[n]["y"] for n in curb_nodes]
        ax.scatter(xs, ys, c="#2ca02c", s=60, zorder=5,
                   edgecolors="black", linewidths=0.5, label="GTFS stops")

    if flex_nodes is not None:
        xs = [G.nodes[n]["x"] for n in flex_nodes]
        ys = [G.nodes[n]["y"] for n in flex_nodes]
        ax.scatter(xs, ys, c="#ff7f0e", s=120, zorder=6, marker="*",
                   edgecolors="black", linewidths=0.5, label="Candidate flex stops")

    if curb_nodes is not None or flex_nodes is not None:
        ax.legend(loc="upper right")

    ax.set_title(title, fontsize=14)
    if save_path is not None:
        fig.savefig(save_path, dpi=300, bbox_inches="tight")
        print(f"Saved plot to {Path(save_path).name}")
    return fig, ax


def _route_coords(G, route_nodes):
    """Longitudes and latitudes of the streets driven along a route."""
    coords = [
        c[:2]
        for u, v in zip(route_nodes, route_nodes[1:])
        for c in _edge_geometry(G, u, v, _fastest_edge(G, u, v)).coords
    ]
    return [c[0] for c in coords], [c[1] for c in coords]


def _detour_bbox(G, result_row, padding=0.008):
    """
    Square (in metres) bounding box around the affected part of the route:
    previous stop -> flex stop -> next stop, including the whole detour.
    """
    i = result_row["insert_after_stop"]
    route = result_row["new_route_nodes"]
    pos = _stop_positions(route, result_row["new_stop_nodes"])
    left, bottom, right, top = bbox_from_nodes(G, route[pos[i]:pos[i + 2] + 1], padding)

    k = np.cos(np.radians((bottom + top) / 2))
    half = max((right - left) * k, top - bottom) / 2
    x, y = (left + right) / 2, (bottom + top) / 2
    return x - half / k, y - half, x + half / k, y + half


def plot_flex_result(G, baseline_route_nodes, stop_nodes, result_row,
                     title=None, bbox=None, save_path=None):
    """
    Map of a single flex stop: baseline route (faint blue), flex route (red),
    GTFS stops (green), flex stop (orange star). Shows the same area as its
    map in plot_all_flex_results unless another bbox is given.
    """
    flex_node = result_row["new_stop_nodes"][result_row["insert_after_stop"] + 1]
    title = title or (
        f"Flex Stop: {result_row['name']} "
        f"(+{result_row['added_min']:.1f} min)"
    )
    if bbox is None:
        bbox = _detour_bbox(G, result_row)

    fig, ax = ox.plot_graph(G, bbox=bbox, node_size=0,
        edge_color="#cccccc", edge_linewidth=0.4,
        bgcolor="white", show=False, close=False)

    ox.plot_graph_route(G, baseline_route_nodes, route_color="#1f77b4",
        route_linewidth=2, route_alpha=0.4, orig_dest_size=0,
        ax=ax, show=False, close=False)
    ox.plot_graph_route(G, result_row["new_route_nodes"], route_color="#d62728",
        route_linewidth=2.5, route_alpha=0.8, orig_dest_size=0,
        ax=ax, show=False, close=False)

    xs = [G.nodes[n]["x"] for n in stop_nodes]
    ys = [G.nodes[n]["y"] for n in stop_nodes]
    ax.scatter(xs, ys, c="#2ca02c", s=50, zorder=5,
               edgecolors="black", linewidths=0.4, label="GTFS stops")
    ax.scatter(G.nodes[flex_node]["x"], G.nodes[flex_node]["y"],
               c="#ff7f0e", s=200, zorder=7, marker="*",
               edgecolors="black", linewidths=0.5,
               label=f"Flex: {result_row['name']}")

    ax.legend(loc="upper right", fontsize=9)
    ax.set_title(title, fontsize=13)
    if save_path:
        fig.savefig(save_path, dpi=300, bbox_inches="tight")
        print(f"Saved to {Path(save_path).name}")
    return fig, ax


def plot_all_flex_results(G, baseline_route_nodes, stop_nodes, results_df,
                          title="All Flex Stops (ranked by added time)",
                          ncols=4, panel_size=5, save_path=None):
    """
    One large figure with a map for every flex stop in results_df, zoomed to
    its detour and ordered by added time (left to right, top to bottom).
    Each map shows the baseline route (faint blue), flex route (red), GTFS
    stops (green) and the flex stop (orange star).
    """
    if results_df.empty:
        print("No flex stop could be routed; nothing to plot.")
        return None, None

    ncols = min(ncols, len(results_df))
    nrows = int(np.ceil(len(results_df) / ncols))
    header = 1.1    # inches kept free for the title and the shared legend
    width, height = ncols * panel_size, nrows * (panel_size + 0.4) + header
    fig, axes = plt.subplots(nrows, ncols, figsize=(width, height),
                             squeeze=False, facecolor="white")
    fig.subplots_adjust(left=0.01, right=0.99, bottom=0.01, top=1 - header / height,
                        wspace=0.04, hspace=0.1)

    # Two-way streets are drawn once
    streets = [
        np.array(_edge_geometry(G, u, v, d).coords)[:, :2]
        for u, v, d in G.edges(data=True) if u <= v or not G.has_edge(v, u)
    ]
    street_min = np.array([xy.min(axis=0) for xy in streets])
    street_max = np.array([xy.max(axis=0) for xy in streets])
    base_xy = _route_coords(G, baseline_route_nodes)
    stop_xy = ([G.nodes[n]["x"] for n in stop_nodes],
               [G.nodes[n]["y"] for n in stop_nodes])

    for ax, (_, row) in zip(axes.flat, results_df.iterrows()):
        left, bottom, right, top = _detour_bbox(G, row)
        flex_node = row["new_stop_nodes"][row["insert_after_stop"] + 1]

        # Draw only the streets inside this map
        inside = ((street_max >= [left, bottom]) & (street_min <= [right, top])).all(axis=1)
        ax.add_collection(LineCollection(
            [streets[i] for i in np.flatnonzero(inside)],
            colors="#cccccc", linewidths=0.4, zorder=1), autolim=False)
        ax.plot(*base_xy, color="#1f77b4", linewidth=2, alpha=0.4, zorder=2,
                label="Baseline route")
        ax.plot(*_route_coords(G, row["new_route_nodes"]), color="#d62728",
                linewidth=2.5, alpha=0.8, zorder=3, label="Route with flex stop")
        ax.scatter(*stop_xy, c="#2ca02c", s=50, zorder=5,
                   edgecolors="black", linewidths=0.4, label="GTFS stops")
        ax.scatter(G.nodes[flex_node]["x"], G.nodes[flex_node]["y"],
                   c="#ff7f0e", s=200, zorder=7, marker="*",
                   edgecolors="black", linewidths=0.5, label="Flex stop")

        ax.set_xlim(left, right)
        ax.set_ylim(bottom, top)
        ax.set_aspect(1 / np.cos(np.radians((bottom + top) / 2)))
        ax.set_xticks([])
        ax.set_yticks([])
        for side in ax.spines.values():
            side.set_edgecolor("#999999")
        ax.set_title(f"Flex Stop: {row['name']} (+{row['added_min']:.1f} min)",
                     fontsize=13)

    for ax in axes.flat[len(results_df):]:
        ax.axis("off")

    fig.suptitle(title, fontsize=22, y=1 - 0.15 / height, va="top")
    handles, labels = axes.flat[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=len(labels), fontsize=13,
               frameon=False, bbox_to_anchor=(0.5, 1 - 0.5 / height))

    if save_path:
        fig.savefig(save_path, dpi=300)
        print(f"Saved to {Path(save_path).name}")
    return fig, axes


def diagnose_flex_stop(G, route_nodes, stop_nodes, results_df, flex_stops_df,
                        candidate_name,
                        uturn_penalty=UTURN_PENALTY_SEC,
                        uturn_threshold=UTURN_ANGLE_THRESHOLD_DEG,
                        traffic_signal_delay=TRAFFIC_SIGNAL_DELAY_SEC,
                        stop_sign_delay=STOP_SIGN_DELAY_SEC,
                        give_way_delay=GIVE_WAY_DELAY_SEC):
    """
    Full breakdown of why a specific flex candidate costs what it does.
    Prints segment-by-segment travel times, intersection hits, and
    compares the inserted segment against the baseline it replaced.
    """
    row = results_df[results_df["name"] == candidate_name].iloc[0]
    flex_row = flex_stops_df[flex_stops_df["name"] == candidate_name].iloc[0]
    flex_node = flex_row["node_id"]
    insert_idx = row["insert_after_stop"]

    def leg(route, stops, i):
        """Part of the route driven between stop i and stop i + 1."""
        pos = _stop_positions(route, stops)
        return route[pos[i]:pos[i + 1] + 1]

    print(f"\n{'='*60}")
    print(f"DIAGNOSTIC: {candidate_name}")
    print(f"{'='*60}")
    print(f"Flex node:          {flex_node}")
    print(f"Snapped to:         ({G.nodes[flex_node]['y']:.6f}, {G.nodes[flex_node]['x']:.6f})")
    print(f"Snap distance:      {flex_row['snap_dist_m']:.1f}m")
    print(f"Inserted after stop index: {insert_idx}")
    print()

    # --- Baseline segment Si -> Si+1 ---
    baseline_path = leg(route_nodes, stop_nodes, insert_idx)
    baseline_t = path_travel_time_with_penalty(G, baseline_path, uturn_penalty, uturn_threshold)

    print(f"BASELINE segment (stop {insert_idx} -> stop {insert_idx+1}):")
    print(f"  Travel time:      {baseline_t/60:.2f} min ({baseline_t:.1f}s)")
    print(f"  Path length:      {len(baseline_path)} nodes")

    # --- Flex segments Si -> flex -> Si+1 ---
    leg1_path = leg(row["new_route_nodes"], row["new_stop_nodes"], insert_idx)
    leg2_path = leg(row["new_route_nodes"], row["new_stop_nodes"], insert_idx + 1)
    leg1_t = path_travel_time_with_penalty(G, leg1_path, uturn_penalty, uturn_threshold)
    leg2_t = path_travel_time_with_penalty(G, leg2_path, uturn_penalty, uturn_threshold)

    print(f"\nFLEX leg 1 (stop {insert_idx} -> flex):")
    print(f"  Travel time:      {leg1_t/60:.2f} min ({leg1_t:.1f}s)")
    print(f"  Path length:      {len(leg1_path)} nodes")

    print(f"\nFLEX leg 2 (flex -> stop {insert_idx+1}):")
    print(f"  Travel time:      {leg2_t/60:.2f} min ({leg2_t:.1f}s)")
    print(f"  Path length:      {len(leg2_path)} nodes")

    raw_added = (leg1_t + leg2_t) - baseline_t
    print(f"\nRaw added travel time: {raw_added/60:.2f} min ({raw_added:.1f}s)")

    # --- Check if flex node is actually ON the baseline path ---
    if flex_node in baseline_path:
        idx_in_path = baseline_path.index(flex_node)
        print(f"\n✓ Flex node IS on the baseline path at position {idx_in_path}/{len(baseline_path)-1}")
        print(f"  Added time should be close to zero — if not, check snapping.")
    else:
        print(f"\n✗ Flex node is NOT on the baseline path")
        print(f"  The bus must detour off-route to reach it.")

    # --- Check what the nearest edge was ---
    (eu, ev, ekey), edge_dist = _nearest_edge(
        G, flex_row["lon"], flex_row["lat"], _routable_nodes(G)
    )
    print(f"\nNearest edge:       ({eu}, {ev}, key={ekey})")
    print(f"Edge dist from input point: {edge_dist:.1f}m")
    edge_data = G.edges[eu, ev, ekey] if G.has_edge(eu, ev, ekey) else {}
    print(f"Edge highway type:  {edge_data.get('highway', 'unknown')}")
    print(f"Edge speed_kph:     {edge_data.get('speed_kph', 'unknown')}")

    # --- Check if best_insertion_index chose the right segment ---
    # "added" is the change in cost of the whole route (excluding dwell)
    print(f"\nDetour cost by segment (to verify insertion choice):")
    router = TurnAwareRouter(G, uturn_penalty, uturn_threshold,
                             traffic_signal_delay, stop_sign_delay, give_way_delay)
    base_cost = router.plan(stop_nodes)[0]
    for i, cost in enumerate(insertion_costs(router, stop_nodes, flex_node)):
        d = path_travel_time_with_penalty(G, leg(route_nodes, stop_nodes, i),
                                          uturn_penalty, uturn_threshold)
        added = cost - base_cost
        vf = d + added
        marker = " <-- CHOSEN" if i == insert_idx else ""
        print(f"  Segment {i}->{i+1}: direct={d/60:.1f}min  via_flex={vf/60:.1f}min  "
              f"added={added/60:.2f}min{marker}")

    # --- Intersection delay on the two flex legs ---
    combined_flex_path = leg1_path[:-1] + leg2_path
    if combined_flex_path:
        isec_delay, isec_points = estimate_intersection_delay(
            G, combined_flex_path,
            traffic_signal_delay=traffic_signal_delay,
            stop_sign_delay=stop_sign_delay,
            give_way_delay=give_way_delay,
        )
        print(f"\nIntersection delay on flex path: {isec_delay/60:.2f} min "
              f"({len(isec_points)} control nodes)")
        for node, delay in isec_points:
            ctrl = G.nodes[node].get("highway", "?")
            print(f"  Node {node}: {ctrl} (+{delay}s)")

    print(f"\nSUMMARY:")
    print(f"  Baseline segment:   {baseline_t/60:.2f} min")
    print(f"  Flex leg 1+2:       {(leg1_t+leg2_t)/60:.2f} min")
    print(f"  Raw detour cost:    {raw_added/60:.2f} min")
    print(f"  Total reported added: {row['added_min']:.2f} min")
    print(f"  Unexplained gap:    {(row['added_min'] - raw_added/60):.2f} min "
          f"(from dwell, signals, U-turns on other segments)")


# ---------------------------------------------------------------------------
# 12. MAIN
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="FRTA Route 41 flex-route analysis")
    parser.add_argument("--show", action="store_true",
                        help="open every map in a window as well as saving it")
    args = parser.parse_args()

    if not (GTFS_DIR / "stops.txt").exists():
        sys.exit(f"GTFS files not found. Put the unzipped FRTA feed in "
                 f"data/{GTFS_DIR.name}/ (see README.md).")
    OUTPUT_DIR.mkdir(exist_ok=True)

    # Consoles without Unicode print "?" instead of stopping with an error
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    if not args.show:
        plt.switch_backend("Agg")    # no display needed

    def finish_figure():
        """Show the current map if asked to, then free its memory."""
        if args.show:
            plt.show()
        plt.close("all")

    # --- Load network ---
    G = get_network()

    inspect_speeds(G)

    # --- Load GTFS ---
    stops, stop_times, trips, routes, shapes = load_gtfs(GTFS_DIR)
    print(routes[["route_id", "route_short_name", "route_long_name"]])

    # -----------------------------------------------------------------------
    # SNAP EVERYTHING FIRST — before building any route paths.
    # Both snap_stops_to_graph and snap_flex_stops modify G in place by
    # splitting edges. Any route_nodes built before snapping will contain
    # references to edges that no longer exist, causing crashes in plotting.
    # -----------------------------------------------------------------------

    # --- Make every street uniquely identifiable by its end nodes ---
    split_parallel_edges(G)

    # --- Snap all GTFS stops ---
    stops_snapped = snap_stops_to_graph(G, stops)

    # --- Snap flex candidates ---
    flex_stops_df = snap_flex_stops(G, FLEX_STOP_CANDIDATES)

    # --- NOW build route path (G is fully modified by all snapping above) ---
    route_nodes, stop_nodes, trip_id = build_route_path(
        G, stops_snapped, stop_times, trips, route_id=ROUTE_ID, trip_index=TRIP_INDEX
    )

    # --- Trip time comparison ---
    gtfs_time    = gtfs_trip_time(stop_times, trip_id)
    network_time = adjusted_trip_time(G, route_nodes, stop_nodes)
    compare_trip_times(gtfs_time, network_time)

    # --- Plot baseline route ---
    route_bbox = bbox_from_nodes(G, route_nodes, padding=0.01)
    plot_network(
        G,
        route_nodes=route_nodes,
        curb_nodes=stop_nodes,
        bbox=route_bbox,
        title="FRTA Route 41 — Baseline",
        save_path=OUTPUT_DIR / "route_41_baseline.png",
    )
    finish_figure()

    # --- Evaluate all candidates ---
    results_df, baseline = evaluate_flex_stops(
        G, route_nodes, stop_nodes, flex_stops_df
    )

    # Uncomment to diagnose a specific candidate:
    # diagnose_flex_stop(G, route_nodes, stop_nodes, results_df, flex_stops_df,
    #                    candidate_name="Berkshire East")

    print("\n--- Flex Stop Results (ranked by added time) ---")
    print(results_df[["name", "insert_after_stop", "baseline_min",
                       "flex_min", "added_min", "stop_uturns"]]
          .to_string(index=False))

    # --- Overview map: all candidates ---
    plot_network(
        G,
        route_nodes=route_nodes,
        curb_nodes=stop_nodes,
        flex_nodes=flex_stops_df["node_id"].tolist(),
        bbox=route_bbox,
        title="Route 41 — All Flex Candidates",
        save_path=OUTPUT_DIR / "route_41_flex_candidates.png",
    )
    finish_figure()

    # --- One large figure with the map of every flex stop ---
    plot_all_flex_results(
        G, route_nodes, stop_nodes, results_df,
        title="Route 41 — All Flex Stops (ranked by added time)",
        save_path=OUTPUT_DIR / "route_41_flex_all_stops.png",
    )
    finish_figure()

    # --- One separate image per flex stop ---
    for _, row in results_df.iterrows():
        plot_flex_result(
            G, route_nodes, stop_nodes, row,
            save_path=OUTPUT_DIR / f"route_41_flex_{row['name'].replace(' ', '_')}.png",
        )
        finish_figure()


if __name__ == "__main__":
    main()
