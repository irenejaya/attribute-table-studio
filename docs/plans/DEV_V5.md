# dev-v5 plan: Data Plot

A new tool, **Data Plot**, that makes plots from a layer's records, with 12
plot types and the options ArcGIS Pro gives each of its charts. It is a tool
of its own, apart from Visualize Statistics and the Pivot Table chart, which
stay as they are.

| Round | Content | Status |
| --- | --- | --- |
| 1 | The Data Plot window, plus Scatter Plot, Line Chart and Bar Chart | Built |
| 2 | Combo Chart, Pie Chart, Histogram, Box Plot | Built |
| 3 | Scatter Plot Matrix, QQ Plot, Matrix Heat Chart, Calendar Heat Chart, Data Clock | Built |
| 4 | Help, README, screenshots, 1.4 changelog | Built |
| 5 | Plots keep their own layer: one list of every plot, the layer in the card, records per plot ([PLOT_MANAGER.md](PLOT_MANAGER.md)) | Built |
| 6 to 8 | Plot editing mode: the mode and the canvas look, added objects, plot files with both, Help ([PLOT_EDIT_MODE.md](PLOT_EDIT_MODE.md)) | Built |

Each round is tested on QGIS 4.4.0 and then QGIS 3.44.14, committed and pushed to
dev-v5, and shown with screenshots before the next round starts. The version
becomes 1.4 when the rounds are done (rounds 5 to 8 were added before the
release).

## Decisions

| Question | Decision |
| --- | --- |
| Name | Data Plot (toolbar, plugin menu, window) |
| Drawing | Qt's own painter, like the current charts: no extra package, the QGIS light or dark look, hover cards, selecting records |
| Opened from | A new toolbar button after Pivot Table and a plugin menu entry, with its own layer box |
| Fields | Fields only, as in ArcGIS Pro (no expressions); a virtual field covers a calculated value |
| Records | Live: All records, the Attribute Explorer's filtered records, Selected records or Visible map extent; the plot redraws by itself when those records or their values change |
| Plot types | All 12, in rounds 1 to 3 |
| Kept | A list of plots per layer, saved in the QGIS project; a plot can also be saved to or loaded from a file |
| Selection | Two-way: selecting on the plot selects the records on the layer, and records selected anywhere are highlighted in the plot |
| Options | As in ArcGIS Pro, listed per type below; options not confirmed on Esri's pages are left out |
| Many points | Every point drawn while it stays readable; past a limit measured in round 1, each spot is shaded by how many records fall on it, with every record counted |
| Window | Plot list on the left, the plot in the middle, its properties on the right; Open in new window shows another plot beside it; dockable; the same look as Visualize Statistics and the Pivot Table (properties in one card with section headers, no tabs) |
| Help | Overview, one tab per plot type (12), More details |
| Version | 1.4 |

## The Data Plot window

```
 ┌───────────────────────────────────────────────────────────────────────────┐
 │ Layer [Parcels ▾]  Records: All records (3,000)   [Change scope ▾] ◩ ⤓ ? ▣ │
 ├──────────────┬──────────────────────────────────────┬─────────────────────┤
 │ Plots        │                                      │ Data ────────────── │
 │ ▸ Value vs   │            (the plot)                │ X-axis [AREA_M2  ▾] │
 │   area       │                                      │ Y-axis [VALUE    ▾] │
 │   Sales per  │                                      │ [+ Add Y field]     │
 │   month      │                                      │ Aggregation [Sum ▾] │
 │              │                                      │ Axes ────────────── │
 │ [+ New plot] │                                      │ Summary ─────────── │
 │ ⧉ ✕ ↑ ↓ ▣ ☰  │                                      │ Appearance ──────── │
 ├──────────────┴──────────────────────────────────────┴─────────────────────┤
 │ Bar Chart  •  5 bars  •  699 of 3,000 records selected                    │
 └───────────────────────────────────────────────────────────────────────────┘
```

- **Layer**: any vector layer, with or without geometry.
- **Records**: All records, Explorer filtered records (when an Attribute
  Explorer is open on the layer), Selected records or Visible map extent. The
  plot follows them live: a new filter, selection, map extent or edit redraws
  it. Big layers are read in the background with progress and Cancel in the
  status bar; QGIS stays usable.
- **New plot**: a list of the 12 types, each with its own icon (drawn for
  this plugin, in the style of its other icons). The new plot is added to the
  layer's list; its fields are chosen in Data, as in ArcGIS Pro.
- **Plot list**: the plots made for this layer. Click to show one; rename,
  duplicate, delete, move up or down; **Open in new window** shows it in a
  second Data Plot window, so two plots can sit side by side.
- **Properties**: one card, as the Visualize Statistics and Pivot Table
  chart cards, with a section for each part of ArcGIS Pro's Chart
  Properties: **Data** (the type's own options, below; an **X-axis** box and
  a **Y-axis** box wherever the type has both), **Time binning** (a date
  along X), **Statistics on the chart**, **Axes**, **Guides**, **Summary**
  and **Appearance** (ArcGIS Pro's Format and General). Every change redraws
  at once; only a new field or a new set of records reads the layer again.
- **Export**: PNG, SVG, copy the image, or the plotted numbers as CSV with
  the layer and records noted.
- **Saving**: every plot (type, fields, options, title) is saved in the QGIS
  project with its layer, and comes back when the project opens. **Save to
  file** and **Load from file** (JSON) move a plot to another project or
  layer with the same field names.
- **Dock**: like the other tools, as a window or docked into QGIS.

### Records and big layers

- Only the fields a plot uses are read, into compact columns (8 bytes a
  value, a small code per text value), as Visualize Statistics already does.
  Changing options, bins, classes, sorting or colours never reads the layer
  again.
- Numbers follow the rules the Explorer and Visualize Statistics already use:
  NULL is counted apart, NaN and infinity are invalid, the standard deviation
  is the population one. Where a type uses the same calculation as Visualize
  Statistics (bins, periods), it uses the same tested code so the numbers
  agree.
- Scatter Plot, Scatter Plot Matrix and QQ Plot draw every point while the
  plot stays readable. Past a limit that I measure in round 1, they shade each
  spot by how many records fall on it (a legend shows the shades). Nothing is
  dropped or sampled, and selecting still works on every record.

### Selection, both ways

- A click on a point, bar, slice, box, cell or wedge selects its records on
  the layer; **Ctrl+click** adds; a **drag** draws a box and selects
  everything inside it (points in Scatter, a range of bars or periods in Bar
  and Line). The map, the Attribute Explorer and other plots follow.
- Records selected anywhere (map, Explorer, another plot) are shown in the
  plot in the project's selection colour: selected points are drawn on top;
  bars, columns and slices show the selected part of each; cells and wedges
  holding selected records get a selection-colour outline and the selected
  count in their hover card.
- Right-click offers **Inspect in Attribute Explorer** for the records under
  the mouse.
- With Records set to Selected records, a selection made on the plot also
  changes the plot's records, as it would in ArcGIS Pro with its selection
  filter on.

## Options common to every plot

From ArcGIS Pro's Chart Properties tabs, shown as sections of the card.

- **Axes**: minimum and maximum of each axis (the data's range by default),
  **Log axis** for number axes.
- **Guides**: add a horizontal or vertical guide at a value; a **to** value
  makes it a range; an optional label.
- **Format**: series colours (the colour-blind checked colours of the current
  charts by default, each one changeable), grid lines on or off, axis lines.
  The background and text follow the QGIS light or dark look.
- **General** (in Appearance, with Format): title, a description shown under
  the plot, axis titles (named from the fields and type until changed),
  legend on or off and its place (Automatic places it as Visualize
  Statistics does: inside the plot, or beside it when it lists series).

## The 12 plot types

Options are from Esri's ArcGIS Pro help and ArcPy chart pages. Options I could
not confirm on those pages are left out.

### Round 1

**Scatter Plot**: the relationship between two number fields.
- **X-axis** and **Y-axis**: number fields.
- **Size by**: an optional third number field sizes each point (a bubble
  plot), with smallest and largest point sizes.
- **Colour**: the layer's own symbology colours (default, as in ArcGIS Pro,
  read from the layer's QGIS style), or one colour.
- **Trend line**: on or off; Linear, or the non-linear Exponential,
  Logarithmic, Power and Polynomial; shows R² and the equation, with a note
  that R² assumes a straight line for the non-linear fits.
- Many points: density shading as above.

**Line Chart**: values over time or along a number.
- **X-axis**: a date or number field.
- **Y-axis**: Count of records, or a numeric field; **Add Y field** adds more
  (one line each). **Aggregation** of the Y fields: Sum, Mean, Median,
  Minimum, Maximum. Or **Split by** a category field (one line per category,
  with one Y field).
- **Time binning**: interval size and unit (default from the data's time
  span), alignment to the first or last record or a reference time, **Trim
  incomplete interval**.
- **Empty bins**: Treat as zero, Connect line or Break line.

**Bar Chart**: a value per category.
- **X-axis**: a text, whole number or date field (dates binned as in Line
  Chart).
- **Y-axis**, **Add Y field**, **Aggregation** and **Split by** as in Line
  Chart.
- **Bars** (ArcGIS Pro's Display multiple series as): Side by side (default),
  Stacked, 100% stacked.
- **Sort**: A → Z, Z → A, Smallest value first, Largest value first (worded
  and drawn as in Visualize Statistics).

### Round 2

**Combo Chart**: bars and lines on one X axis.
- X: a date, number or category field (dates binned as in Line Chart). By
  default the record count of each category or interval is a bar series on the
  left axis.
- **Series**: each series is a field and an aggregation, drawn as **bar** or
  **line**, on the **Left y-axis** or **Right y-axis**. Each axis scales to
  its own series; an axis holding a bar series starts at 0.
- **Empty bins**: Treat as zero or Treat as null.

**Pie Chart**: shares of a whole.
- Slices are the categories of a field (count, or an aggregation of a number
  field), or several number fields (one slice each).
- **Grouping threshold**: slices under this percentage are put together as
  **Other** (default 0%, every slice shown).
- **Donut**: the hole as a percentage of the pie (0 is a full pie).

**Histogram**: the distribution of one number field.
- **Number of bins**: the square root of the record count by default,
  changeable.
- **Mean**, **Median** and **Standard deviation** lines (one each side of the
  mean), each on or off with its colour.
- **Show Normal distribution**.
- **Transformation**: None, Logarithmic, Square root (a preview of the field
  made more normal).
- **Split by**: a category field gives one small histogram per category,
  several per row, with a larger preview of the one clicked.

**Box Plot**: spread and outliers.
- One or more number fields; with several, **Standardize values (z-score)**
  is on by default so they share one axis.
- **Split by**: a category field, one box per category for each field.
- **Show outliers**: points beyond 1.5 × the interquartile range from the box,
  or whiskers to the extremes when off.

### Round 3

**Scatter Plot Matrix**: every pair of several number fields.
- Number fields: two or more.
- **Lower left**: R² values with a colour gradient, scatter plots, or empty.
- **Upper right**: scatter plots, a **Preview plot** (a larger view of the
  cell clicked), or empty.
- **Diagonal**: histograms of each field, or the field names.
- Trend line in the small scatter plots.

**QQ Plot**: is a field normally distributed, or do two fields share a
distribution?
- X: a number field; Y: optional second number field. Without Y the field is
  compared with a normal distribution.
- **Reference line** on or off.
- **Transformation**: None, Logarithmic, Square root, Inverse, Box-Cox.

**Matrix Heat Chart**: a grid of two fields.
- Columns and rows: date, integer or text fields; a date field can be binned
  (interval, alignment, trim incomplete), separately for columns and rows.
- **Aggregation**: Count, or Sum, Mean, Median, Minimum, Maximum of a number
  field, which colours the cells.
- **Classification**: Equal interval, Geometric interval, Natural breaks,
  Quantile; number of classes; colour ramp (QGIS's colour ramps).

**Calendar Heat Chart**: values on a calendar.
- Date: a date field.
- **Calendar type**: Year by month and day of month, or Week by day of week
  and hour of day.
- **View**: Single (all years or weeks pooled into one grid) or Sequential
  (one grid per year or week).
- **Aggregation**: Count, or Sum, Mean, Median, Minimum, Maximum of a number
  field.
- **Include leap day**; classification and colour ramp as in Matrix Heat.

**Data Clock**: a year (or week, or day) as a clock.
- Date: a date field.
- **Rings and wedges**: Years and Months, Years and Weeks, Years and Days,
  Weeks and Days, Days and Hours.
- **Aggregation**: Count, Sum, Mean, Median, Minimum, Maximum.
- **Classification**: Equal interval, Geometric interval, Natural breaks,
  Quantile; number of classes; colour ramp.
- As in ArcGIS Pro, the last week of a year holds the extra day (two in a
  leap year).

## Round 4: Help and documents

- The Data Plot gets its own Help (its ? button), like the other tools:
  **Overview** (window, plot list, records, selection, export), one tab per
  plot type with a picture of that plot and its numbered properties, and
  **More details** with the full written help. Pictures use made-up data and
  are made by `tests/qgis/make_help_images.py`.
- README: a Data Plot section with screenshots (made-up data, light and
  dark).
- metadata.txt: version 1.4, the 1.4 changelog, the description and about
  text name four tools.

## How it is checked

- Unit tests for the numbers of every type (no QGIS needed): bins, periods,
  aggregations, trend lines and R², quartiles and outliers, QQ quantiles,
  classifications, clock and calendar binning, density shading.
- QGIS tests: the window, each type on memory and GeoPackage layers, live
  records, two-way selection, saving in the project and to a file, export,
  docking, on QGIS 4.4.0 and then QGIS 3.44.14.
- A big-layer test (made-up layer of millions of records) for read time,
  redraw time and memory, with the measured numbers written here.

## Round 1 built

The Data Plot window with Scatter Plot, Line Chart and Bar Chart, as planned,
with these choices made while building:

- The window takes the look of the other tools: the properties are one card
  with section headers (Data, Time binning, Statistics on the chart, Axes,
  Guides, Summary, Appearance) and "Label [box]" rows, as the Visualize
  Statistics and Pivot Table chart cards, rather than ArcGIS Pro's tabs; the
  top row is the Pivot Table's (Layer, the records, Change scope, then the
  square buttons); the plot list sits in a card like Build your table, with
  New plot under it.
- Line and Bar Chart have an **X-axis** box and a **Y-axis** box; the first
  Y-axis box also offers Count of records, and **Add Y field** adds a series,
  each with a remove button, as the Pivot Table's values.
- A new plot starts with its fields empty and asks for them (as ArcGIS Pro
  does), so it never opens on an ID field with thousands of categories.
- Bars with a Mean, Median, Minimum or Maximum have no selected part; a strip
  in the selection colour at the bar's base marks a bar that holds selected
  records. Count and Sum bars show their selected part.
- A Bar Chart draws at most 1,000 bars (in the chosen order); the status bar
  says how many records the others hold.
- Split by keeps the rule of Visualize Statistics: the 8 categories with the
  most records get their own colour, the rest form an exact Other.

Measured on this container (headless QGIS 4.4.0, a 1,000 x 700 plot):

| Scatter points | Drawn one by one | Shaded |
| --- | --- | --- |
| 10,000 | 18 ms | 13 ms |
| 50,000 | 61 ms | 15 ms |
| 100,000 | 113 ms | 15 ms |
| 200,000 | 228 ms | 16 ms |
| 500,000 | 514 ms | 29 ms |
| 1,000,000 | | 55 ms |
| 5,000,000 | | 288 ms |

So a scatter plot draws every point up to 100,000 points (about 0.1 s) and
shades above that. Drawing each point from a ready-made image, rather than
painting each circle, took 100,000 points from 2.9 s to 0.11 s. Hovering
never redraws the plot: it is kept as an image.

On a made-up GeoPackage table of 1,000,000 records (5 fields), each plot was
ready in 2.8 to 4.7 s (Scatter Plot with a trend line 3.1 s, Line Chart of a
monthly mean 4.7 s, Bar Chart of medians split by a 51-value field 2.8 s);
QGIS never paused for more than 68 ms meanwhile. Changing the trend type took
0.2 s with no new read, and showing a selection of 100,000 records 0.3 s.

On the same table of 10,000,000 records:

| Plot | Ready in | Longest pause of QGIS | Peak memory of QGIS |
| --- | --- | --- | --- |
| Scatter Plot with a trend line | 44 s | 37 ms | 1.4 GB |
| Line Chart, mean per month | 68 s | 131 ms | 1.8 GB |
| Bar Chart, medians split by a 51-value field | 37 s | 57 ms | 1.8 GB |

Changing the trend type took 1.8 s with no new read; showing a selection of
1,000,000 records took 1.0 s. A plot reads two or three fields where
Visualize Statistics reads one (18 to 34 s at 10 million records), and the
Line Chart's dates cost the most to read; reading dates faster is left for a
later round.

## Round 2 built

Combo Chart, Pie Chart, Histogram and Box Plot, as planned, with these
choices made while building:

- Attribute Explorer has a **Data Plot** button in its top bar, between
  Visualize Statistics and Pivot Table: an icon with a menu (like Export, so
  the row keeps its labels) that lists the 12 plot types; picking one opens
  Data Plot on the layer, with the Explorer's filtered records and a new plot
  of that type. New plot in Data Plot lists the 12 types too; the types of
  round 3 are greyed out until they are built.
- **Combo Chart**: the X-axis box, then one row of boxes per series (Y-axis:
  Count of records or a number field, its aggregation, Bar or Line, Left or
  Right y-axis) and **Add series**. Categories come A → Z. "Treat as zero"
  makes an interval without records 0; a category whose records have no value
  (NULL) has no value either way.
- **Pie Chart**: slices largest first, clockwise from 12 o'clock; the share of
  each in the legend and the hover card (no text on the slices, as the
  unconfirmed slice labels were left out). Other is exact: a mean of Other is
  the mean of its records. A selection fills its share of a Count or Sum
  slice; for the other aggregations the slice's rim shows it.
- **Histogram**: Auto bins are the square root of the record count, at most
  64 (the limit Esri's Spanish help gives); a bin runs from its lower edge up
  to its upper edge, the last one including the maximum. The logarithmic
  transformation is the natural logarithm. With Split by, the small
  histograms share the bins and the scale; ArcPy's mini charts per row and
  preview chart are there, and a click on a small histogram's title shows it
  in the preview.
- **Box Plot**: the X-axis box is the category (None: one box per field), the
  Y-axis boxes the number fields (**Add Y field**). Quartiles use linear
  interpolation between the closest ranks. A box with selected records gets
  an outline in the selection colour; selected outliers turn that colour.

## Round 3 built

Scatter Plot Matrix, QQ Plot, Matrix Heat Chart, Calendar Heat Chart and Data
Clock, as planned; all 12 types are now in New plot and in Attribute
Explorer's Data Plot menu. Choices made while building:

- **Scatter Plot Matrix**: Field rows with **Add field**; R² of each pair on
  the records with both values, shaded by its strength. The preview plot
  fills the upper right corner; a click on a small plot or an R² cell shows
  that pair in it. Small plots draw up to 4,000 points one by one (the
  preview up to 20,000) and shade above that.
- **QQ Plot**: the field's sorted values against the standard normal
  quantiles at the proportions (i - 0.5) / n, or two fields' values at the same proportions
  (each point is then a record of the field with fewer values). The reference
  line runs through the first and third quartiles. Box-Cox's lambda is the
  one between -2 and 2 that makes the field most normal (largest
  log-likelihood, on at most 100,000 values). Both come from SciPy when QGIS
  has it (QGIS 3.44.16 and later ship it) and from the plugin's own
  calculation otherwise; the tests check that the two agree. The boxes are named **Field**
  and **Compare with**, as the plot has no X field and Y field of its own.
- **Matrix Heat Chart**, **Calendar Heat Chart**, **Data Clock**: the cell
  colours come from a **Classification** section: Equal interval, Geometric
  interval (class widths growing by a constant ratio), Natural breaks (Jenks,
  on a sample of at most 1,000 values) or Quantile, 2 to 10 classes, and any
  colour ramp of the QGIS default style (Viridis to start). Cells without
  records stay empty. A sequential calendar draws at most 60 grids (the
  latest), a data clock at most 200 rings.

## Polish after Round 3

- **One label column per card**: the labels of a settings card share one
  width (the widest label), so every box and dropdown starts and ends at the
  same place; done in Data Plot, Visualize Statistics and the Pivot Table
  chart. Long labels are shortened, the full wording in the tooltip:
  Aggregation → Aggregate, Transformation → Transform, Calendar type →
  Calendar, Rings and wedges → Rings, Grouping threshold → Threshold, Mini
  charts per row → Per row, Colour ramp → Ramp, X / Y axis title → X / Y
  title, Right Y min / max → Right min / max, Compare with → Compare. Colour
  buttons are as wide as the boxes above them.
- **Option icons**: trend line types, transformations and the Bars choices
  (side by side, stacked, 100% stacked) show a small painted picture of their
  shape, also in Visualize Statistics and the Pivot Table chart.
- **Layout of the plot list**: of two mock-ups (A: a Plot box in the top row
  with the list's actions in a menu; B: a Plots button that hides the list
  card), B was chosen. The **Plots** button (checkable, top left) hides the
  Plots card and the plot takes its width; every window opens with the card
  shown (not remembered). New plot moved to the right of the Plots heading
  and the list's buttons to just under it, above the list.

## Round 4 built

- **Help**: the Data Plot's ? button opens Overview, one tab per plot type
  (Bar, Line, Combo, Pie, Histogram, Box Plot, Scatter, Scatter Matrix, QQ
  Plot, Matrix Heat, Calendar, Data Clock) and More details. Each picture
  shows the plot beside its settings card with red numbered badges on the
  type's own rows and on a bar, slice, cell or the legend; the window's
  height is trimmed so the card never ends in half a row. Short tab names
  keep the 14 tabs in one row. Pictures: `tests/qgis/make_help_images.py`
  (made-up parcels).
- **README**: Data Plot in the tool table, its own section with two
  screenshots (the bar chart with records selected, the scatter plot with the
  plot list hidden), light and dark. The other screenshots were made again,
  as they showed the Explorer's top bar without the Data Plot button and the
  settings cards before their boxes were lined up.
- **metadata.txt**: version 1.4 and its changelog.
- Fixed while making the pictures: a series' colour row squeezed its name to
  a letter or two (the elided label was ignored by the row's layout), and the
  scatter plot matrix's preview cut its y labels when they ran to millions.
  `make_screenshots.py` had stopped at the Explorer selection since 1.3 (an
  array of record ids where QGIS wants a list).

## Additions after Round 4

- **Scatter plot, several Y fields** (asked for after Round 4): Add Y field
  as in the Line chart; every record gives a point per Y field, each field
  in its own colour (the layer's symbology colours stay for one Y field),
  with its own legend entry. A record counts once in the selection, the
  Records and the CSV (a row per record, a column per Y field).
- **Trend line controls of a spreadsheet**, per Y field: Forward and
  Backward forecast the line in X units (the axis makes room), Set intercept
  fixes the value at X = 0 for linear, polynomial and exponential trends (R²
  then about the intercept, 1 - residual / sum of (y - intercept)², as
  spreadsheet trend lines give it; logarithmic and power trends have none),
  and Show puts the equation and R² in the legend, where the other charts of
  the tool keep theirs. The line is drawn over the data and its forecast, no
  longer across the whole axis. Plots saved before keep their one trend on
  the first Y field.
- **Each Y field's trend settings in a section that opens and closes**:
  under Statistics on the chart a header per Y field sums its trend up
  ("AREA_M2 · Linear trend (forecast)"); a click shows or hides its
  settings, so several Y fields do not fill the card. A plot with one Y
  field shows them open; what is open is kept while the card is rebuilt.
- **Point shapes**: circle, square, filled triangle, cross and x, chosen in
  Appearance beside each Y field's colour (a square button with the shapes in
  its menu), or in a Shape row with one Y field; the legend shows each
  field's shape, and the SVG export draws them as vectors.
- **Asked and left out for now**: several Y fields for Histogram and QQ
  Plot, Visualize Statistics and the Pivot Table chart.

## Plots that keep their layer (Round 5), plot editing mode (Rounds 6 to 8)

- [PLOT_MANAGER.md](PLOT_MANAGER.md), **built** as Round 5: the list holds
  every plot of the project, each keeps its own layer, chosen in the
  settings card, and its own records.
- [PLOT_EDIT_MODE.md](PLOT_EDIT_MODE.md), **built** as Rounds 6 to 8: an Edit plot mode for what is drawn inside the canvas
  (grid lines, series lines, backgrounds) and objects added to it (text
  boxes, horizontal and vertical lines, arrows, pictures), with the plot and
  its settings frozen meanwhile; plot files carry the look and the objects,
  so a plot file is the style to reuse.

## Stability check before the release

Asked for after Round 8: Data Plot must not slow down or break the other
tools, Attribute Explorer above all. Measured on made-up GeoPackage tables
with headless QGIS 4.4 and 3.44 in this container.

- **Attribute Explorer's code**: since 1.3 only the Data Plot button
  changed. Its menu is now filled when it first opens, so the Explorer never
  loads or waits for Data Plot's modules (if Data Plot cannot load, the menu
  shows a greyed line and the message log says why).
- **Attribute Explorer against 1.3** (QGIS 4.4; 3.44 within the same
  run-to-run variation):

  | | 1,000,000 records: 1.3 | now | 10,000,000 records: 1.3 | now |
  | --- | --- | --- | --- | --- |
  | Open, statistics of every column | 7.3 s | 6.7 s | 79 s | 70 s |
  | Filter (a text field is one of two values) | 0.32 s | 0.34 s | 2.9 s | 2.5 s |
  | Filter cleared | 2.9 s | 3.1 s | 30.5 s | 30.1 s |
  | Sort by a number, all records | 0.39 s | 0.37 s | 4.2 s | 4.5 s |
  | Scroll from top to bottom (40 steps) | 1.17 s | 1.18 s | 1.20 s | 1.21 s |

  The longest pause of QGIS varied as much between runs as between the
  versions (filter cleared at 1,000,000 records: 53 to 109 ms in three runs
  of 1.3, 88 to 170 ms in three runs now, with no Explorer code changed in
  that path); at 10,000,000 records opening paused at most 142 ms on 1.3 and
  76 ms now.
- **Reads at the same time** (found by the check): two background reads at
  once each took about six times as long as alone, as Python's lock passed
  between them at every feature (two reads of 1,000,000 records: 34 s
  together, 2.7 s alone). With Data Plot open, an Explorer field
  calculation of 200,000 values left the Explorer updating for 34.5 s. The
  reads now take turns in a read lane (`core/read_lane.py`): the Explorer's
  reads go first; Pivot Table's, Visualize Statistics' and Data Plot's take
  turns of 0.05 s, so a short read never waits for a long one. Two reads
  together now take 5.75 s; after the same calculation the Explorer is up to
  date in 8.7 s with Data Plot open and 8.9 s without (3.44: 8.6 s both;
  runs vary from 7.3 to 9.1 s here, 1.3 took 7.6 s), the plot in 12.4 s.
- **Every control used once** (`test_21`): every control of every plot
  type's settings card and of Edit plot's cards (about 530 and 440) on both
  versions, catching any error. It found one: a plot drawn with a newer read
  than the one it was built from (an error on a field just added). A plot
  now keeps the table it was built from until its next build, and lets it go
  with its data.
- **Pauses on 1,000,000 records** (QGIS 4.4): a scatter plot with two Y
  fields 832 to 22 ms, changing its trend type 746 to 18 ms, showing a
  selection of 100,000 records 1.63 s to 0.18 s (pause 686 to 20 ms), a box
  plot 491 to 30 ms. Records are counted once with a mask of the table
  instead of numpy's unique (0.85 s for two million values), and a box
  plot's outliers are drawn once per spot.

## Additions after the stability check

- **Add to plot**: the edit group's Add button is named Add to plot.
- **Legend places**: besides Automatic, Right of the plot, Under the plot
  and Hidden, the legend can go inside the plot at its top right, top left
  or bottom right corner, or above the plot (in rows, as under it).
  Automatic stays as in Visualize Statistics: a legend of colours (bars,
  slices, series) right of the plot, one of lines and points inside it, in
  the top corner (right or left) that hides fewer points or bars; it never
  takes a bottom corner.
- **Legend box transparency** (Appearance, under Legend, 0 to 100 %): the
  plot shows through the box, the entries stay solid; greyed for a legend
  above or under the plot (no box) or hidden. Plot files keep it; plots
  saved before draw a solid box.
- **Closing the project without saving**: the plots go with it (they are
  kept in the project, and a new plot marks the project as changed, so QGIS
  asks to save it). Closing it no longer raised an error when the layer made
  active last was already gone.
- Help pictures made again: Data Plot's for the new row, and Visualize
  Statistics', the Pivot Table chart's and Quick update's, which still
  showed the cards from before their labels were lined up in this version.

## Not in this plan

- Charts on the map (pie or bar symbols per feature).
- Changing Visualize Statistics or the Pivot Table chart.
