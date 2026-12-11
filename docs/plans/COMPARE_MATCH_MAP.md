# dev-v6 plan: Geometry and Table Compare, matching by location and the map

Two additions to Geometry and Table Compare, agreed in the discussion of
missing features:

1. **Matching by location**, for data without a shared ID field (a new
   survey of the same features, a digitised update).
2. **A closer link to the map**: the map follows the rows, and the rows
   follow the map, as in QGIS's attribute table and form view.

| Round | Content | Status |
| --- | --- | --- |
| 1 | Matching by location: the Match box, pairing points, lines and polygons, splits and merges | Built |
| 2 | The map: selection both ways, auto pan or zoom, Previous / Next change, the current row's highlight | Planned |

Each round is tested on QGIS 4.4 and then 3.44, committed and pushed to
dev-v6, and shown with screenshots of made-up data before the next starts.

## Decisions

| Question | Decision |
| --- | --- |
| Matching | A **Match** box: *By ID field* (as now), *By location*, *By ID, then location* |
| By ID field | Unchanged: the exports still match the v1.1 fixtures byte for byte (`tests/qgis/test_compare_regression.py`) |
| Points | Paired with the nearest point within a set distance |
| Lines and polygons | Paired by overlap, or within the set distance when they do not overlap |
| Splits and merges | Paired with the best match; the others show as Added (a split) or Deleted (a merge), and both rows are flagged |
| Ties | Flagged *Ambiguous*; the lower feature ID is paired |
| Selection | Both ways: rows select features, features selected on the map select rows |
| Following the map | *Auto pan* and *Auto zoom* as you move through the rows |
| Moving through changes | *Previous change* and *Next change* buttons |
| The current row | Highlighted on the map: OLD outlined, NEW filled, cleared when you move on |
| Zoom to selection | Stays as it is |

## Round 1: matching by location

### The Match box

In the setup card's second row, where the Join field was:

```
 Match  [ By ID, then location v ]  Join field [ PARCEL_ID v ]  Distance [ 1.000 m ]
        [ By ID field            ]
        [ By location            ]
```

- **By ID field**: the tool as it is now. Nothing else on the card changes.
- **By location**: the Join field box is replaced by a **Distance** box,
  in the NEW layer's units (OLD is moved into the NEW layer's CRS first, as
  the geometry comparison already does). With a geographic CRS the unit is
  degrees, and the box's tooltip says to use a projected CRS for metres.
- **By ID, then location**: records are paired by ID first; the records
  left over (those that would show as Added or Deleted, and those with an
  empty ID) are then paired by location among themselves. Both boxes show.

### How records are paired

All pairs are found with QGIS's spatial index on the NEW layer, so each
OLD feature is checked only against the NEW features near it.

- **Points**: each OLD point's candidates are the NEW points within the
  distance; the score is the distance (smaller is better).
- **Polygons**: candidates overlap the OLD polygon or lie within the
  distance of it. The score is the shared area over the area of both
  together (intersection ÷ union). Polygons that only lie within the
  distance score below any that overlap, nearer first.
- **Lines**: as polygons, with length: the length of each line that lies
  within the distance of the other, over the total length of both.

Pairs are then taken best score first, each feature used once. A feature
with no candidate left is Deleted (OLD) or Added (NEW), as now.

- **Split** (one OLD feature, several NEW ones): the best NEW match is its
  pair, shown as Modified or Unchanged as usual; the other NEW pieces show
  as Added. All of these rows are flagged *Split*. A NEW piece counts as a
  piece of the OLD feature when over half of it lies within it, so a
  neighbour that only touches it is not flagged.
- **Merge** (several OLD features, one NEW one): the best OLD match is its
  pair; the other OLD features show as Deleted. All are flagged *Merged*
  (with the same over-half rule).
- **Ambiguous**: two candidates with the same score to 6 significant
  digits (two identical points, for example; reprojection noise is below
  that). The one with the lower feature ID is paired, so the result
  is the same every run, and both rows are flagged *Ambiguous*.

A feature without a geometry cannot be paired by location: it shows as
Added or Deleted, and Validate counts them.

### What the table shows

- Three columns after Decision, before the fields: **_match** (*ID*,
  *Location, 0.4 m apart*, *Location, 60.0% in common*, then the flags
  *Split*, *Merged*, *Ambiguous*), **_old_fid** and **_new_fid**. The
  _match tooltip gives both feature IDs, the distance or the share in
  common, and for a split or merge the IDs of the other pieces. With *By
  ID field* the columns are not there.
- _match can be filtered with the value filter as any other column; an
  **N flagged** label in the Review row shows how many rows need a look.
- Rows are in order of the NEW feature ID, the OLD-only rows after them;
  with *By ID, then location* the ID pairs come first, by ID.
- Modified and Unchanged mean what they mean now: the compared fields and,
  with *Compare geometry* ticked, the geometry of the pair.
- Accept, Reject, Show changes on map, Zoom to selection and the exports
  work on the pairs as they do on ID pairs. The CSV, Excel and GeoPackage
  exports gain the three columns; the Excel summary records the match
  setting with the distance, and the rows flagged. With *By ID field* the
  exports do not change.

### Validate

With a location match, Validate also reports: features without a geometry
on each side, the CRS used and the distance unit (a warning in degrees),
with *By ID, then location* how many pair by ID, and then the pairing
itself: how many records pair, how many are left on each side and how
many rows are flagged. (Counting candidates was the plan; it flags every
pair of touching polygons, so Validate runs the pairing instead.)

### Code

- `core/compare_match.py` (new): the pairing, with no Qt widgets, so it can
  be unit tested with made-up geometries. It returns the pairs, the left
  over features and the flags.
- `ui/geotable_compare.py`: the Match and Distance boxes, a row key for
  each pair (the ID, as now, or the two feature IDs), the three match
  columns, the flagged count, Validate.
- `core/compare_export.py`: the three match columns in the exports, only
  for a location match.

### Tests

- Unit tests of `core/compare_match.py`: points, lines, polygons, a split,
  a merge, a tie, a touching neighbour, features without geometry, the
  distance limit, the same result every run (`tests/test_compare_match.py`).
  OLD in another CRS is checked in QGIS, where the reprojection happens.
- QGIS tests on made-up layers: each Match setting run through the window,
  decisions, the three exports, Validate, Zoom to selection
  (`tests/qgis/test_compare_match_qgis.py`).
- The v1.1 regression test, unchanged, for *By ID field*.
- Timing on made-up layers of 10,000 and 100,000 features of each type,
  reported in this plan when built.

### Timing

QGIS 4.4, headless, one run each. Made-up memory layers in EPSG:28356: a
10 m grid of points, 8 m lines or 8 m squares; NEW moved by up to 0.3 m,
2% of OLD gone, 2% new features away from the grid, 5% of one value
changed. Distance 1 m. *Engine* is `compare_match.match` alone; the other
columns are Compare OLD → NEW in the window, start to finish. The longest
pause is the longest time the window did not answer during a location
match without Compare geometry. The 10,000 rows are each from a run of
their own; the 100,000 rows from one run, each after the 10,000 run of
the same type.

| Features | Engine | By ID | By location | By location + geometry | Longest pause |
| --- | --- | --- | --- | --- | --- |
| 10,000 points | 0.19 s | 0.91 s | 1.87 s | 4.02 s | 0.17 s |
| 10,000 lines | 0.65 s | 0.95 s | 2.30 s | 4.84 s | 0.17 s |
| 10,000 polygons | 0.31 s | 0.95 s | 2.03 s | 5.15 s | 0.17 s |
| 100,000 points | 2.24 s | 9.25 s | 19.33 s | 39.26 s | 0.70 s |
| 100,000 lines | 8.33 s | 8.15 s | 21.35 s | 41.81 s | 0.70 s |
| 100,000 polygons | 3.49 s | 7.62 s | 17.64 s | 43.27 s | 0.71 s |

In every run the location match made exactly the pairs the ID made
(9,794 of 10,000 and 98,023 of 100,000; the rest gone or new) and
flagged nothing.

The first measurement had pauses of 2.4 to 2.9 s at 100,000 features:
reading the records, building the spatial index and the passes after
the scoring did not let the window draw. They now do, at most every
0.1 s (`compare_match.ticker`). The longest pauses left (0.7 s) come
while the records are read, between one record and the next; By ID's
longest pauses in the same runs were 0.46 to 0.73 s. With Compare geometry, the step after the geometry comparison
(freeing the geometries and making the review points) still pauses for
1.8 to 2.4 s at 100,000 features; By ID with Compare geometry runs the
same step, unchanged from v1.1.

## Round 2: the map

The compare window gets a map group in its review bar:

```
 [Link selection] [Auto pan | Auto zoom]  [< Previous change] [Next change >]  [Zoom to selection]
```

- **Link selection** (on by default, remembered): selecting rows selects
  their features on both layers, without moving the map; selecting
  features on the map (OLD or NEW) selects their rows. A row hidden by a
  filter stays hidden; the status line says how many selected features
  have no row showing. Turning it off leaves selections as they are.
- **Auto pan** and **Auto zoom** (as in QGIS's form view; one or neither,
  remembered): moving to a row pans or zooms the map to its pair. Off by
  default.
- **Previous change** and **Next change**: move to the previous or next
  row that is not Unchanged, among the rows showing, in the table's
  current sort. With Auto pan or Auto zoom on, the map follows.
- **The current row's highlight**: the row's OLD feature outlined in the
  OLD colour and its NEW feature filled in the NEW colour (half
  transparent), drawn with QGIS's own temporary highlight, as the Identify
  tool's. It moves with the current row and is cleared when the window
  closes or Compare runs again. Nothing is added to the project.
- **Zoom to selection** stays as it is.

### Code

- `ui/geotable_compare.py`: the map group, the selection link (with a
  guard so the two directions do not trigger each other), the current
  row's highlight and the Previous / Next moves.

### Tests

- QGIS tests: rows to features and features to rows, on two layers and on
  one layer compared with itself; filters hiding selected rows; auto pan
  and zoom moving the map extent; Previous / Next over a filtered, sorted
  table; the highlight made, moved and cleared; layers removed while the
  window is open.
- Timing of selection both ways with 100,000 rows, reported here when
  built.

## Defaults chosen

These can change before or after the build:

- Distance: 1 unit of the NEW layer's CRS.
- Link selection on; Auto pan and Auto zoom off.
- Ambiguous pairs go to the lower feature ID.
