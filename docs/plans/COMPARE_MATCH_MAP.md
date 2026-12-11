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
| 2 | The map: selection both ways, auto pan or zoom, Previous / Next change, the current row's highlight | Built |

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

Built. The map buttons have a row of their own, **Map**, under the Review
row (the plan put them in the Review row, which has no room for eight
buttons); Zoom to selection and Show on map moved there from the Review
row:

```
 Map  [Link selection]  [Highlight] [Auto pan] [Auto zoom]  [Previous change] [Next change]  [Zoom to selection] [Show on map]
```

- **Link selection** (on by default, remembered): selecting rows selects
  their features on both layers, without moving the map; one cell is
  enough. Selecting features on the map (OLD or NEW) selects their rows,
  and the other layer then selects the features of those rows. A row
  hidden by a filter stays hidden; the status line says how many selected
  features have no row showing (hidden, or added after Compare). Turning
  it off leaves selections as they are; turning it on selects the
  features of the selected rows. A guard keeps the two directions from
  triggering each other, and Zoom to selection's own selecting does not
  change the rows.
- **Highlight** (on by default, remembered): the current row's OLD
  feature outlined in the OLD colour and its NEW feature filled in the
  NEW colour (fill alpha 90 of 255), with QGIS's `QgsHighlight`. It moves
  with the current row and goes when the row is filtered out, the
  window closes, Compare runs again or a compared layer is removed. The
  plan had it always on; it is a switch, as QGIS's form view's Highlight
  button.
- **Auto pan** and **Auto zoom** (one or neither, remembered, off by
  default): as QGIS's form view, Auto pan centres the map on the row's
  pair only when it is not wholly in view, and Auto zoom uses QGIS's
  `zoomToFeatureExtent` (a point is centred at the same scale). Turning
  one on moves the map to the current row at once.
- **Previous change** and **Next change**: the previous or next row that is
  not Unchanged, among the rows showing, in the table's current sort; the
  row becomes current and selected, so the highlight, the map and the
  linked selection follow. At the ends the status line says *No change
  above* or *No change below*.
- **Zoom to selection** and **Show on map** are unchanged.

### Code

- `ui/geotable_compare.py`: the Map row, the selection link (both ways,
  with lookups from feature IDs to row keys built once a run and from row
  keys to rows built again after a sort), the current row's highlight,
  Auto pan and zoom, and the Previous / Next moves. A burst of row moves
  is followed once (30 ms), and a drag over rows selects features once
  (60 ms).
- `core/settings.py`: `compare/linkSelection`, `compare/highlightRow`,
  `compare/followMap` (`none`, `pan` or `zoom`).

### Tests

- `tests/qgis/test_compare_map_qgis.py`: the switches and their memory,
  rows to features (rows, one cell, hidden rows left out, the link off and
  on again, the map not moving), features to rows (either layer, the other
  layer following, hidden rows counted, after a sort, nothing selected,
  Zoom to selection), one layer compared with itself, the highlight (made,
  moved, switched off and on, filtered out, Compare again, the window
  closed), Auto pan and Auto zoom moving the map extent, Previous / Next
  over a filtered, sorted table, and both layers removed in turn while the
  window is open.

### Timing

100,000 made-up polygons in each layer, compared by ID; one run each,
headless, in seconds.

| Step | QGIS 4.4 | QGIS 3.44 |
| --- | --- | --- |
| Rows to features: all rows | 0.26 | 0.32 |
| Rows to features: every other row (50,000) | 0.25 | 0.28 |
| Features to rows: all, first time (lookups built) | 0.55 | 0.59 |
| Features to rows: all, again | 0.29 | 0.24 |
| Features to rows: every other feature (50,000 separate rows) | 0.31 | 0.31 |
| Features to rows: every tenth feature | 0.10 | 0.14 |
| Features to rows: one feature | 0.03 | 0.06 |
| Features to rows: one feature after a sort (row lookup built again) | 0.19 | 0.28 |
| The current row's highlight | 0.005 | 0.003 |
| Next change, with none below (whole table read) | 0.09 | 0.12 |

The first build took 33 s to select 50,000 separate rows from the map: Qt
compares a new table selection with the old one range by range. The old
selection is now cleared first, which brought it to 0.31 s.

## Defaults chosen

These can change before or after the build:

- Distance: 1 unit of the NEW layer's CRS.
- Link selection and Highlight on; Auto pan and Auto zoom off.
- Ambiguous pairs go to the lower feature ID.
