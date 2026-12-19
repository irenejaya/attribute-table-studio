# -*- coding: utf-8 -*-
# Attribute Table Studio - https://github.com/irenejaya/attribute-table-studio
# Copyright (C) 2026 Irene Jaya. Licensed under the GNU GPL v3 with an
# attribution term (section 7(b)): see LICENSE and ADDITIONAL_TERMS.md.
"""Help of each tool: a window with a tab per part of the tool.

The picture tabs (:mod:`.help_pages`) show a picture of that part with red
numbered badges and the numbered explanations beside it; the last tab,
More details, keeps the full written help below.
"""

import html
import os

from qgis.PyQt.QtCore import QRectF, QSize, Qt, QUrl
from qgis.PyQt.QtGui import QColor, QFont, QPainter, QPixmap, QTextDocument
from qgis.PyQt.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QSizePolicy, QSplitter, QTabWidget, QTextBrowser,
    QVBoxLayout, QWidget,
)

from . import icons
from .help_pages import PAGES
from .theme import Metrics, Theme, stylesheet

HELP_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "help")
PICTURE_SCALE = 2                # the pictures are saved at twice their size
BADGE = "#d32f2f"

EXPLORER_HELP = """
<h3>Attribute Explorer</h3>
<p>A table of the active layer with statistics attached above every
column. It opens read-only; <b>Edit</b> starts editing the layer. Open it
from the toolbar, the plugin menu, a layer's right-click menu (<i>Open in
Attribute Explorer</i>) or the shortcut (default <b>Ctrl+Alt+T</b> when it
is free). A layer's table opens in a tab of the Explorer window used last,
one tab per layer; opening it again shows its tab (see <i>Tabs</i> below).
<b>Layer</b> switches the tab to another layer (a layer that has a tab goes
to its tab);
the refresh icon beside it loads the layer selected in the Layers panel
(greyed out when that layer is already shown or is not a vector layer or
table). The number beside them is the layer's record count, followed in
brackets by the records shown in the table when that is different: <b>9,434
(484)</b>.</p>
<h4>Filters</h4>
<ul>
<li>Every column has a filter below its name. Click the symbol on the left
to choose the operator: text <i>contains, does not contain, equals, is not,
starts with, is one of, is not one of, is NULL, is not NULL</i>; numbers
<i>=, ≠, &lt;, ≤, &gt;, ≥, between, is one of, is not one of</i>; dates
<i>on, before, after, between</i> (with a calendar); booleans <i>true, false,
NULL</i>. The "not" filters keep the NULL records (a NULL value is not
'Residential'), unless NULL is one of the values left out; picking values
(▾) from a "not" filter leaves them out.</li>
<li>Filters in different columns combine with <b>AND</b>; ticked values in
one column combine with <b>OR</b> (use ▾ to pick values).</li>
<li>Typing applies after a short pause; <b>Enter</b> applies at once. An
invalid value is outlined red and the last valid result stays on screen.</li>
<li><b>Clear filters</b> (the funnel with a cross, top right) removes every
filter; <i>Clear this filter</i> in an operator menu or the ✕ in a filter box
clears one column. In the value list (▾), click <i>Value</i> or
<i>Records</i> to sort it.</li>
</ul>
<h4>Statistics</h4>
<p>Profiles describe exactly the records in scope (all filtered rows, not
only the visible screen): missing (NULL) and distinct counts, top
categories with shares of non-NULL values, histograms with min / max,
earliest / latest dates and true / false counts. Hover a bar (histogram,
category or true / false) for its count; hover elsewhere on the card for a
brief summary. Click a profile for the full statistics (sum, mean, median,
standard deviation, frequency list): select values or rows and press
<b>Ctrl+C</b>, or use <b>Copy ▾</b> (summary, distribution or everything, as
tab-separated text that pastes into Excel) and <b>Export ▾</b> (an Excel
workbook with Summary and Distribution sheets, or either as CSV). Shares are
exported as numbers; the workbook and <i>Everything</i> also record the
layer, field, active filters and record count.
NULL is missing; zero and empty text are values. <b>Σ Summary: On / Off</b>
collapses the strip; the chart icon beside it opens Visualize Statistics. Statistics are exact and calculated in the
background - visible columns first.</p>
<p><b>Big layers</b> (more than 50,000 records): the records show first and
the statistics of all shown columns follow from one read of the layer. The
values read are kept, so a filter, a View scope or a drill-through works out
its statistics without reading the layer again, and sorting by a kept column
takes seconds. They take memory while the explorer is open (about 600 MB for
10 million records of 5 fields): <b>Settings › Memory for fast filters</b>
sets how much (automatic: about 10 % of the computer's memory). An edit or a
field change lets them go and the next read keeps them again.</p>
<h4>Coded values</h4>
<p>A field with a <b>Value Map</b>, <b>Value Relation</b> or <b>Relation
Reference</b> widget (<i>Layer Properties › Attributes Form</i>) shows its
names, as QGIS's attribute table does: <i>Residential</i>, not the stored
<i>R</i>. A stored value the widget has no name for shows as QGIS shows it,
in brackets: <i>(X)</i>. A <b>Date/Time</b> widget's display format is used
as well. Hover a cell for its stored value; <b>Copy Raw Value</b>
(right-click a cell) copies it. The statistics cards, the value list, Find,
Visualize Statistics and sorting follow the names, and typed text filters
(contains, equals, starts with and their "not" twins) match the names.
Number filters still compare the stored codes, and Copy of rows, exports and
the Field Calculator use the stored values. Reading and counting work on the
stored values, so big layers are as fast as before. A Value Relation or
Relation Reference whose other table has more than 100,000 records shows
the stored values; its column name's tooltip says so.</p>
<h4>Selection and map</h4>
<p>Select features with the tick boxes / row numbers (a click selects only
that feature, Ctrl+click adds or removes it, Shift+click or a drag selects a
range - also while editing); the table and the map selection stay in sync.
A click on a cell only frames it, as while editing: the arrow keys move the
frame and <b>Ctrl+C</b> copies the cell's value (<b>Ctrl+Shift+C</b> copies
the selected rows). Selecting features
on the map scrolls the table to the first of them; after a sort or a filter
the table shows its top, or the first selected feature. Filtering never changes
the map selection. <b>Selected only</b> limits the table and the
statistics to the selected features. <b>Zoom to selection</b> zooms the map;
double-click a row to zoom to one feature. The icon left of <b>Select ▾</b>
deselects the features of this layer. <b>Select ▾</b> has, as QGIS's
attribute table, <i>Select All Features</i> and <i>Invert Selection</i> (the
whole layer, filtered or not), with <i>Select Shown Features</i> and
<i>Invert Selection of Shown Features</i> while the table is filtered, then
<i>Deselect Features from All Layers</i>, <i>Select Features by
Expression…</i>, <i>Select Features by Value…</i> and pan / zoom to the
selection; its first line says how many selected features are outside the
current view. Menu entries that open a dialog end with "…".</p>
<h4>View</h4>
<ul>
<li><b>View ▾</b> switches between <b>Table View</b>, <b>Form View</b>
(the layer's configured form with a record list; edits in the form are
written when you move to another record or back to the table) and
<b>Transposed View</b> (the table turned on its side: the fields run down
the left, each with its filter box, and each record is a column with its
tick box and number at the top, to read records side by side). The
Transposed View shows the table's records and does what the table does:
its filters (set in either view), sort, selection, editing, copying, menus,
Find and Go to field; a click on a field name selects the field, a
double-click sorts by it. The summary statistics stay in Table View. A
layer with more records than it can draw side by side (about 33 million)
asks for a filter instead.</li>
<li>Scope, named as in the QGIS attribute table: <i>Show All Features</i>,
<i>Show Selected Features</i> (same as <b>Selected only</b>), <i>Show
Features Visible on Map</i> (follows the map extent), <i>Show Features with
Failing Constraints</i> (hard and soft counts in the status bar) and
<i>Show Edited and New Features</i> (unsaved changes). Column filters
always apply on top.</li>
<li><i>Advanced Filter (Expression)</i> opens the expression bar on the
left of the edit row, as the QGIS attribute table's filter box: type or edit
the expression there and press <b>Enter</b> or <b>Apply</b> (an invalid one
says why and cannot be applied; <b>Escape</b> puts the applied one back;
<b>…</b> opens QGIS's Expression Builder). <b>☆</b> saves the expression
among the layer's stored filter expressions (shared with QGIS) or loads one;
<b>×</b> removes the filter. In a narrow window the edit row moves its
less used commands into <b>More</b> to keep room for the box. <i>Stored
Filter Expressions</i> reuses the layer's saved ones; <i>Filter by Form</i>
uses the layer's form in search mode. <b>Clear filters</b> clears the
expression too.</li>
<li><i>Case-Sensitive Text Filters</i>, <i>Move Selection to Top</i> (keeps
the filtered records, only moves the selection up), <i>Sort by
Expression</i>, <i>Conditional Formatting</i> (the layer's own rules,
painted in the table) and <i>Autosize All Columns</i>. Right-click a column name for sorting,
widths, hiding, the field calculator, renaming, deleting and field properties.</li>
</ul>
<h4>Editing</h4>
<p>The second row holds the editing commands (and, while in use, the
expression filter on its left). The status bar's line says what the table
and its statistics show: the scope, the records shown of those available,
the selection and the filters (listed on hover). <b>Edit</b> starts or stops editing the
layer. The edit session is the layer's own: the map, the native attribute
table and every other QGIS tool share it, and edits made there show up here.
The right of the status bar says whether the layer is read only or being
edited (orange) and how many unsaved changes it has (red when a save
failed). Buttons that cannot be used say why in their tooltip.</p>
<ul>
<li>While editing, as while browsing, a click only frames a cell (it does
not change the selection); double-click, F2 or typing opens the field's configured QGIS
widget. <b>Enter</b> or <b>Tab</b> write the value, <b>Escape</b> cancels
that cell. A value breaking a hard constraint stays in the editor with the
reason; a soft constraint writes it and warns. Virtual, joined and read-only
fields cannot be edited.</li>
<li>Unsaved cells have an amber corner. <b>Save edits</b> (or
<b>Ctrl+S</b>) saves every unsaved change of the layer - including records
hidden by filters and edits made elsewhere - and editing stays on. If saving
fails the edits are kept and the provider's message is shown.
<b>Discard</b> asks first. <b>Undo</b> / <b>Redo</b> (<b>Ctrl+Z</b> /
<b>Ctrl+Y</b>) use the layer's undo stack.</li>
<li><b>Add</b> adds a record in the table (the arrow offers the form);
<b>Delete</b> deletes the selected features and tells you when some of them
are not shown. <b>Cut</b>, <b>Copy</b> and <b>Paste</b> use the QGIS feature
clipboard. A status link <i>Show edited and new</i> switches to that
scope.</li>
<li><b>Field calculator</b> opens QGIS's own Field Calculator for this
layer, exactly as the native attribute table does: update a field (or the
geometry), or create a new or virtual field, for the whole layer or only the
selected features. It starts editing when needed.</li>
<li><b>Quick update</b> opens when editing starts, like the native
attribute table's field calculation bar (turn this off in Settings, <i>Show
Quick update when editing starts</i>; its button still hides it). Pick a
field and an expression, then <b>Update All</b> - or
<b>Update Filtered</b> while the table is filtered (column, expression or
form filters, or a scope such as selected / visible on map) - or
<b>Update Selected</b> (every selected feature, shown or not).
<b>Preview</b> shows the first values without writing. Values are calculated
and stored as QGIS does it (<i>$area</i> / <i>$length</i> on the project's
ellipsoid, <i>@row_number</i>, rounding to the field precision, values that
cannot be stored become NULL).</li>
<li>What can be edited is what the layer provides: with the <b>map
filter</b> (query) off, every record - even <b>Update All</b> and the Field
calculator reach records the table filters hide; with the map filter on,
only the records the map shows.</li>
<li><b>Multi edit</b> opens the form for the selected features: only fields
you change are written. Field calculator, Quick update and Multi edit are
each one undo step.</li>
<li><b>New field</b> / <b>Delete field</b> change the layer's schema (stored
or virtual fields); <b>Reload</b> re-reads the data source. <i>Rename
Field…</i> (right-click a column name) renames a field as QGIS's Fields tab
does: it starts editing when needed, checks the new name as you type (empty,
already used, longer than a shapefile's 10 characters) and is one undo step
until <b>Save edits</b>; the column keeps its filter, width, place and sort.
Expressions that use the old name are not changed. The ☰ menu holds
the feature form, layer actions, copy as text, set NULL, <i>Review Unsaved
Changes</i>, <i>Layer Properties…</i> (QGIS's own, on its usual page) and the
native attribute table.</li>
<li><b>Field properties</b> (beside <i>Join table</i>, also <i>Field
Properties…</i> in a column name's right-click menu, which picks that field)
shows every field in one grid, as QGIS's Fields tab and ArcGIS's Fields view:
<i>Visible</i> (the Explorer column), <i>Read only</i>, <i>Field name</i>,
<i>Alias</i>, <i>Allow NULL</i>, <i>Unique</i> and the <i>Default value</i>
(an expression, optionally also <i>On update</i>) can be changed; type,
length, precision, origin (data source, joined, virtual, new) and comment
are shown. <i>Search / Filter fields</i> narrows the rows; a row with a
change shows its name in bold. <b>OK</b> applies everything together (a new
name is renamed in the edit session, written by <b>Save edits</b>; the other
settings are saved in the project, as in Layer Properties); <b>Cancel</b>
changes nothing. Settings the data source fixes, or that do not apply to a
joined or virtual field, are greyed with the reason on hover.
<b>Layer Properties…</b> opens QGIS's Fields page for the rest.</li>
<li><b>Join table</b> (beside <i>New field</i>; no editing needed) adds a
QGIS layer join, as <i>Layer Properties › Joins</i> does. Choose the
<b>Join layer</b> in the box, or drop a CSV, Excel, GeoPackage or shapefile
on the window from your file manager. The box's list has a search box and
shows the layers under their Layers panel groups: type part of a layer's name
or a group's name, and each match shows its groups (<i>Planning › Zoning</i>),
so two layers with the same name can be told apart; ↑ ↓ and Enter pick one.
The button beside the box uses the layer selected in the Layers panel.
Under <b>Field match</b> the two fields
are proposed (a field name both share) and the window counts how many records
will match before you join: values match as text (12, 12.0 and "12" are the
same), NULL never matches, and when a join value repeats a record gets the
last matching row. Tick the fields to add (none are ticked at first; <i>Search / Filter fields</i> narrows the
list; <i>All</i> and <i>None</i> then tick the fields shown). The joined fields are named with
QGIS's default prefix (the join layer's name and _) unless you tick
<b>Custom field name prefix</b>, as in QGIS's own window; a name the layer
already has is left out by QGIS, and the window says so. A dropped file
becomes a layer of the project when you press <b>OK</b>. <i>Joins on this layer</i> lists the joins, each
with Remove. As in <i>Layer Properties › Joins</i>, nothing changes until
<b>OK</b>: Remove marks a join (struck through, with <i>Undo</i> to keep it);
<b>OK</b> removes the marked joins and adds the new join, if a join layer is
chosen (choose <i>No layer</i> in the box to only remove); <b>Cancel</b>
leaves the layer as it was.</li>
<li>Closing the explorer while the layer has unsaved edits asks: save and
close, close and keep the layer's edits, or cancel. Nothing is discarded
without asking.</li>
<li>While editing, the <b>map filter</b> is frozen: the table only shows the
records the map shows. Stop editing to change the map filter or turn it
off.</li>
</ul>
<p>Settings can open the explorer with <b>F6</b> (all records),
<b>Shift+F6</b> (selected) and <b>Ctrl+F6</b> (visible on map) instead of the
native attribute table; turning it off gives the keys back.</p>
<h4>Map filter</h4>
<p>The funnel button next to <b>Dock</b> (the mark QGIS shows beside a filtered
layer) turns the <b>map filter</b> on: the map (and every other tool) then
shows only the records of the table filters. Change a filter and the map
follows. The map filter is temporary: click the button again, close the
explorer or switch it to another layer and every feature is shown again,
while the table keeps its filters until <b>Clear filters</b>. A filter the
layer already has (Layer Properties &gt; Source &gt; Query Builder) is kept
underneath and comes back untouched; saving the project while the map
filter is on saves only that filter. If the Query Builder filter is changed
while the map filter is on, that change wins and the map filter goes off.
While the layer is being edited the map filter is frozen as it is (QGIS
does not allow filter changes during editing); stop editing to change it or
turn it off. An explorer closed during editing gives the layer its own
filter back as soon as editing stops.</p>
<h4>Columns, sorting, export</h4>
<p><b>Go to field</b> in the top row: type part of a field name and pick
it (or press Enter for the first match) to scroll that column to the middle
of the table; its heading is highlighted for a moment, and a hidden column
is shown again. The list shows each field's type icon, name and QGIS type.</p>
<p>Click a column name to select the whole column (Ctrl+click adds or removes
one, Shift+click a range; <b>Ctrl+C</b> copies their values for the records
shown, with the field names first; clicking a cell or <b>Escape</b> clears it).
Double-click a column name to sort (again for descending, a third time to
reset). NULL counts as the smallest value, as in QGIS's attribute table: first
in an ascending sort, last in a descending one. Right-click a name and choose <b>Freeze Column</b> to keep it at the
left edge while the other columns scroll (as in ArcGIS Pro; several can be
frozen, in the order you freeze them); <b>Unfreeze Column</b> lets it scroll
again as the first scrolling column, and <b>Unfreeze All Columns</b> frees
them all. Only the view changes, never the layer's field order; frozen
columns are kept with the layer's column layout. Drag names to reorder, drag
edges to resize, and use the
<b>Columns</b> icon to show, hide and reorder (Shift+click selects a range
of fields, Ctrl+click adds one; <b>Space</b> or <b>Toggle Selection</b> ticks
them together); the layout is saved with the layer in the project. <b>Export</b> writes the filtered records to Excel
or CSV with the scope recorded; <b>Ctrl+Shift+C</b> copies the selected
rows (<b>Ctrl+C</b> the framed cell).
<b>Pivot Table</b> passes the filtered records to the Pivot Table.</p>
<p><b>Ctrl+Home</b> / <b>Ctrl+End</b> jump to the first / last record and
<b>Page Up</b> / <b>Page Down</b> move a page (click a cell first);
right-click the scroll bar for <i>Top</i> and <i>Bottom</i>.</p>
<p>QGIS's attribute table keys do the same here: <b>Ctrl+E</b> start / stop
editing, <b>Ctrl+S</b> save edits, <b>Ctrl+Z</b> / <b>Ctrl+Shift+Z</b>
undo / redo, <b>Del</b> delete the selected features, <b>Ctrl+X</b> / <b>Ctrl+V</b>
cut / paste features, <b>Ctrl+A</b> select all features, <b>Ctrl+R</b>
invert the selection, <b>Ctrl+Shift+A</b> deselect, <b>Ctrl+J</b> /
<b>Ctrl+P</b> zoom / pan to the selection, <b>Ctrl+W</b> new field,
<b>Ctrl+L</b> delete field, <b>Ctrl+I</b> field calculator. Docked, Ctrl+J,
Ctrl+P and Ctrl+Shift+A are QGIS's main window's, as with QGIS's docked
table.</p>
<h4>Tabs</h4>
<p>Several layers' tables share one Explorer window, one tab per layer, as in
ArcGIS Pro's attribute table. Each tab is a whole explorer: its filters,
sort, selection, view and edit session stay with it while another tab is
shown. A new table opens in a new tab at the end of the Explorer window used
last.</p>
<ul>
<li>A tab shows the layer's icon and name, a pencil while the layer is being
edited (yellow, or orange with unsaved edits) and a close cross. Hover it for the full name, the layer's groups and its record
count.</li>
<li>Click a tab to show it; middle-click it or click its cross to close it;
drag it along the row to change the order.</li>
<li>Right-click a tab: <i>Close</i>, <i>Close Others</i>, <i>Close All</i>,
<i>Move to New Window</i> (the tab, with its filters, sort and edits, in a
window of its own).</li>
<li><b>+</b> after the last tab opens the layer list: type to search the
layers and their groups, then click one (or press <b>Enter</b>) to open its
table in a new tab of this window.</li>
<li><b>Ctrl+PageDown</b> / <b>Ctrl+PageUp</b> show the next / previous tab
and <b>Ctrl+F4</b> closes the tab. In the Explorer's own window
<b>Ctrl+Tab</b> / <b>Ctrl+Shift+Tab</b> switch tabs too; docked they stay
QGIS's (<i>Toggle Panel Visibility</i>, <i>Toggle Map Only</i>).
<b>Ctrl+W</b> stays <i>New field</i>.</li>
<li>Closing a tab with unsaved edits asks first (<i>Save and close</i>,
<i>Close and keep layer edits</i>, <i>Cancel</i>); closing the window,
<i>Close Others</i> or <i>Close All</i> asks once and lists the layers with
unsaved edits.</li>
<li>Docked, the whole window is one panel with its tabs on top. A layer
removed from the project closes its tab; the last tab closing closes the
window.</li>
<li><i>Settings › Open each layer's table in</i>: <i>A tab in one window</i>
(the default) or <i>Its own window</i>, as before version 1.6.</li>
</ul>
<h4>Find and Replace</h4>
<p>The magnifier left of the map filter, or <b>Ctrl+F</b>, opens the find
bar at the top right of the rows; <b>Ctrl+H</b> (or its chevron) adds the
Replace line. It finds the text in every cell shown, as the table shows it,
ignoring case unless <b>Match case</b> (Cc) is on; <b>Match whole cell</b>
(ab) and <b>Regular expression</b> (.*) refine it. NULL cells never match.
Matches are tinted and counted ("3 of 128"); the current one is framed
(<b>Ctrl+C</b> copies it). <b>Enter</b> / <b>Shift+Enter</b> (or <b>F3</b> /
<b>Shift+F3</b>) move to the next / previous match; <b>Escape</b> closes the
bar. Find never filters or selects.</p>
<p>Replace works while the layer is being edited (<b>Start editing</b> is in
the bar), in text fields that can be edited: <b>Replace</b> (Enter in the
Replace box) changes the framed match and moves on; <b>Replace All</b>
(<b>Ctrl+Alt+Enter</b>) changes every match in the records shown as one
undo step, unsaved until <b>Save edits</b>. Number, date and true / false
matches are found but never replaced, and neither are the names of a field
with a Value Map, Value Relation or Relation Reference (Find matches the
names, the field holds the codes). With a regular expression, $1 … $99
put back a group and $&amp; the whole match.</p>
"""

CHART_HELP = """
<h3>Visualize Statistics</h3>
<p>A full chart of one column of an Attribute Explorer, for the records the
explorer shows (its filters, View scope, map extent or pivot records).
Click the chart icon beside <b>Σ Summary</b> (it charts the selected column,
or the column of the current cell), right-click a column name and choose
<b>Visualize Statistics…</b>, or click <b>Chart…</b> in a column's statistics
popup. Each explorer has one chart
window; <b>Field</b> switches the column. It closes with its explorer, and
<b>Dock</b> puts it in the QGIS window (and back).</p>
<h4>Charts</h4>
<p><b>Chart</b> offers every field a <b>Histogram</b> (vertical columns) and
a <b>Bar chart</b> (horizontal bars); text starts as a bar chart, numbers
and dates as a histogram.</p>
<ul>
<li><b>Numbers</b> (and times): the histogram has equal-width bins from the
minimum to the maximum (the last bin holds the maximum); <b>Bins</b> sets
their number, whole numbers spanning a few values get one bar each. Mean,
median, ± 1 standard deviation and a normal distribution curve can be drawn
on it. The bar chart has one bar per value (handy for codes).</li>
<li><b>Text</b> and true / false: one bar or column per value. <b>Sort</b>
(as in ArcGIS Pro): A → Z or Z → A by the values (numbers: smallest or
largest value first), fewest or most records first (the default), or
<b>Custom order…</b>, where you drag the values into place (choose it again
to change the order). Show the top 10 or 25 and Other, or all values; <b>Values</b> shows records or shares, and NULL can be
a bar. Names that don't fit under their columns are slanted.</li>
<li><b>Dates</b>: records per day, week (from Monday), month, quarter or
year; <b>Auto</b> picks about 120 bars at most.</li>
</ul>
<p><b>Split by</b> counts every bar per value of a second field, or of an
expression (the ε button opens the QGIS expression builder, e.g.
<i>"AREA_M2" &gt; 1000</i>), stacked or side by side (<b>Bars</b>): the 8 most
common values get their own colour (checked for colour-blind readers), the
rest form Other. <b>Scale</b> (linear,
logarithmic, square root) lets small bars show beside very tall ones.</p>
<h4>Selecting</h4>
<p>Click a bar to select its records on the layer (the map and the table
follow); <b>Ctrl+click</b> adds a bar and a drag across bars selects the
range. With Split by, a click on a coloured part selects that value in that
bar, and a click on a legend entry selects that value in every bar. The
selected records of every bar are drawn from its base in the project's
selection colour, also for a selection made on the map, so a bar can be
partly selected; the legend and the hover card give the numbers.
<b>Selected only</b> charts only the selected records and <b>Clear the
chart selection</b> deselects them.</p>
<h4>Statistics and export</h4>
<p>The <b>Statistics</b> list matches the explorer's (population standard
deviation; NULL and unusable values counted apart) and adds skewness and
kurtosis (3 for a normal distribution). <b>Export</b> saves the chart as a
PNG or SVG image, copies it, or writes the bars to CSV with the scope
recorded next to it.</p>
<h4>Big layers</h4>
<p>The records are read in the background (progress and Cancel in the status
bar) and only compact columns are kept, about 25 bytes a record, so a layer
of 10 million records charts without freezing QGIS. Bins, sorting and
intervals are worked out again from those columns without reading the
layer; a new field, Split by or Selected only reads it again.</p>
"""

PIVOT_HELP = """
<h3>Pivot Table</h3>
<p>A pivot table <b>groups records</b> by the values of one or more fields
and <b>summarises</b> each group - for example the number of parcels and the
average land value for every land use, or for every land use and owner
type.</p>
<h4>Build one in five steps</h4>
<ol>
<li><b>Layer and input.</b> Pick the <b>Layer</b> at the top left, then
<b>Change scope</b> to choose which records feed the pivot: <i>All available
records</i>, the <i>Explorer filtered records</i> (open Attribute Explorer
and filter first) or the <i>Selected records</i>. The line next to the layer
says which input is in use.</li>
<li><b>Rows</b> (on the left, under <i>Build your table</i>): choose the field
to group by - one result row per value. <b>Add row</b> groups by a second
field inside the first (e.g. land use, then owner type).</li>
<li><b>Columns</b> (optional): choose a field to spread across the top. The
result becomes a cross tab - one column per value of that field. Leave it at
<i>None</i> for a simple grouped list.</li>
<li><b>Values</b>: what to calculate for each group. Pick the operator
first, then the field it reads (the list offers the fields that suit it):
<i># Count records</i> (no field needed), <i>n Count non-NULL</i>,
<i>≠ Count distinct</i>, <i>≡ List distinct</i> (the different values of the
field, A to Z, separated by commas - e.g. the inlet types of every pit), or
for numbers <i>Σ Sum, x̄ Mean, x̃ Median, ↓ Min, ↑ Max</i> and
<i>σ Std dev (population)</i>. Hover an operator in the list for what it
does. Type a label if you like. <b>Add value</b> adds another measure; the
same field may be used twice (e.g. its mean and its max).</li>
<li>Optionally <b>Add filter</b> to use only part of the input (all filters
must match), then press <b>Build Pivot</b>.</li>
</ol>
<p><b>Example:</b> Rows = <i>LAND_USE</i>, Columns = <i>OWNER_TYPE</i>,
Values = <i>Count records</i> and <i>LAND_VALUE - Mean</i> gives, for every
land use, the number of parcels and their mean land value for each owner
type, with totals.</p>
<h4>Reading the result</h4>
<ul>
<li>The header shows how many records were used. <i>Show record count</i>
and <i>Show grand total</i> (under Options) add those rows and columns.</li>
<li><b>Double-click</b> a result to open the records behind it in Attribute
Explorer.</li>
</ul>
<h4>Chart the result</h4>
<p>The <b>chart icon</b> next to <b>Build Pivot</b> opens the built pivot as
a chart, in the window of Visualize Statistics: <b>one bar per row</b> of
the pivot. <b>Value</b> picks which of the pivot's values the bars show (the
first one at first, or <i>Records</i>); <b>Chart</b> draws vertical columns
or horizontal bars. With a column field, the <b>columns of the pivot become
the colours</b> of the bars: <i>Stacked</i> (the parts add up to the row's
total) or <i>Side by side</i>. A mean, median, minimum, maximum, standard
deviation or distinct count does not add up, so those are always side by
side. More than 8 columns: the 8 with the most records keep their own
colour, the rest are shown together as <i>Other</i> (worked out from their
records, so a mean of Other is the mean of those records).</p>
<ul>
<li><b>Hover</b> a bar for its numbers: the value of each column, the total,
its records and how many of them are selected.</li>
<li><b>Click</b> a bar to select its records on the layer (<b>Ctrl+click</b>
adds, <b>drag</b> across bars selects the range); click a coloured part for
that column's records only, or a colour in the legend for that column across
the chart. A bar turns the selection colour once all its records are selected
(for a count of records, the selected ones fill it from the bottom).
<b>Right-click</b> a bar to <i>Inspect Contributing Records</i> in Attribute
Explorer, as a double-click on the table does.</li>
<li><b>Sort</b> keeps the table's order (sort the table by a column to
reorder the chart), or A → Z, Z → A, smallest or largest value first.
<b>Show</b> keeps the first rows of a long pivot. Negative values hang below
the 0 line (or left of it).</li>
<li>The chart follows the pivot: a new <b>Build Pivot</b> draws it again.
After an edit of the layer, selecting from the chart waits for a new
Build Pivot. <b>Export</b> saves the chart as a PNG or SVG image, copies it,
or writes the bars as CSV.</li>
</ul>
<h4>Rules</h4>
<ul>
<li>Numeric measures skip NULL and keep zero; a group with no valid value
shows NULL. A missing cross-tab combination shows NULL (Count records: 0).</li>
<li>Totals are calculated from the contributing records, never by
averaging the group results.</li>
<li>NULL groups are shown separately from the text "NULL".</li>
</ul>
<h4>Input and refresh</h4>
<p>The records of the scope are captured when the input is set; later
edits, selection or Explorer filter changes mark the result stale - use
<b>Refresh input</b> then <b>Build Pivot</b>. Double-click a result to open
its contributing records in Attribute Explorer (paused while stale).</p>
<h4>Layouts and export</h4>
<p><b>Save layout</b> stores the recipe (fields, values, filters - never the
results) in the project or a file; <b>Load layout</b> restores it.
<b>Export</b> writes Excel, CSV or a non-spatial GeoPackage table with the
layout and scope recorded.</p>
"""

COMPARE_HELP = """
<h3>Geometry and Table Compare</h3>
<p><b>What it is for:</b> tracking what changed between two versions of the
same dataset - an <b>OLD</b> baseline (for example the last issued layer)
and a <b>NEW</b> update (for example a revised delivery). Every feature is
matched by a unique ID, by location, or both, and reported as <b>Added</b>, <b>Deleted</b>,
<b>Modified</b> or <b>Unchanged</b>, so you can check an update value by
value, decide which changes to accept, and keep a record of that review.
Your layers are <b>never edited</b>.</p>
<h4>How to use</h4>
<ol>
<li>Pick the <b>OLD</b> and <b>NEW</b> layers (<b>Swap</b> exchanges
them).</li>
<li>Choose how records are paired in <b>Match</b>: <b>By ID field</b>,
<b>By location</b>, or <b>By ID, then location</b> (see below).</li>
<li>Choose the <b>Join field</b> - the unique ID present in both layers
(for example a parcel or asset ID). By location, set the <b>Distance</b>
instead: how far apart two records can be and still pair, in the NEW
layer's units.</li>
<li>Optionally limit the attributes with <b>Field(s) to Compare</b>, and
tick <b>Compare geometry</b> to compare the shapes too.</li>
<li>Press <b>Validate Data</b> to check for duplicate or missing IDs and
field differences (the broom button clears these results).</li>
<li>Press <b>Compare OLD → NEW</b>.</li>
</ol>
<h4>Matching by location</h4>
<p>For layers without a shared ID, for example a survey redone from scratch.
Both layers must be points, lines or polygons; a layer in another CRS is
reprojected to the NEW layer's CRS for the match.</p>
<ul>
<li><b>Points</b> pair with the nearest point within the distance.</li>
<li><b>Lines and polygons</b> pair with the feature they share the most
with (the overlap, or for lines the length within the distance); without
an overlap, the nearest within the distance.</li>
<li>The best pairs are taken first and each record pairs once. A record
with no pair is Added (NEW) or Deleted (OLD).</li>
<li><b>By ID, then location</b> pairs by the Join field first, then pairs
the records left over (and those with an empty ID) by location.</li>
<li>Three columns come first: <b>_match</b> (how the pair was made, for
example <i>Location, 0.4 m apart</i>), <b>_old_fid</b> and
<b>_new_fid</b>. A row is flagged in <b>_match</b> when the pairing may need
a look: <b>Split</b> (one OLD became several NEW; the other pieces are
Added), <b>Merged</b> (several OLD became one NEW; the others are Deleted)
or <b>Ambiguous</b> (a tie; the lower feature ID was paired). The Review row
shows how many rows are flagged.</li>
<li><b>Validate Data</b> runs the pairing and reports how many records
pair, how many are left and how many are flagged.</li>
<li>In a layer in degrees the distance is in degrees too: reproject the
layers to a projected CRS for a distance in metres.</li>
</ul>
<h4>Reading the results</h4>
<ul>
<li>The <b>Results</b> row sorts every feature into four kinds, matched by
the <b>Join field</b>, each with its own row colour and, beside it, the
number of features of that kind:
<ul>
<li><b>Added</b> - in NEW only: its ID is not in OLD.</li>
<li><b>Deleted</b> - in OLD only: its ID is missing from NEW.</li>
<li><b>Modified</b> - in both, and at least one compared value differs
(with <b>Compare geometry</b>, a shape measure counts too).</li>
<li><b>Unchanged</b> - in both, with every compared value the same.</li>
</ul>
Untick a kind to hide its rows (or click its box); the counts stay the
same. <b>Filter by value</b> shows only the rows with a value containing the
text, in the field picked beside it (<b>All fields</b> searches every
field).</li>
<li>A pink <b>Changed</b> cell shows the OLD value on the left and the
NEW value on the right of the divider (blank = empty / NULL).</li>
</ul>
<h4>Reviewing changes</h4>
<ul>
<li>Right-click changed values and choose <b>Accept</b> (keeps the NEW value,
lime <b>Accepted</b>), <b>Reject</b> (keeps the OLD value, lavender
<b>Rejected</b>) or <b>Reset</b>. Select several cells to decide them
together.</li>
<li>The <b>Accept / Reject / Reset</b> buttons (or <i>Accept row</i> in the
right-click menu) decide every changed value of the selected rows, or of all
visible rows. Added rows are decided as a whole.</li>
<li>The <b>Decision</b> column follows the values: <i>Accepted</i>,
<i>Rejected</i>, <i>Mixed</i> (some each way) or <i>Pending 1/3</i> while
values are still undecided.</li>
<li><b>Which fields changed?</b> Click the <b>Changed</b> chip of the Review
row: one line per field that changed, most changes first, with the number of
modified records it changed in, their share and a small bar. Hover a field
for how many of its changes are accepted, rejected or still pending. Click a
field to show only the records where it changed (the table scrolls to its
column and the chip turns bold); <b>All</b> shows every change again.</li>
</ul>
<h4>On the map</h4>
<p>The <b>Map</b> row connects the table and the map. Nothing is added to the
project and your layers are not edited.</p>
<ul>
<li><b>Link selection</b> (on by default): selecting rows selects their
features in the OLD and NEW layers, without moving the map. Selecting
features on the map, in either layer, selects their rows, and the other
layer selects the features of those rows. A row hidden by the filters stays
hidden; the status line says how many selected features have no row
showing. Turn it off to keep the selections apart.</li>
<li><b>Highlight</b> (on by default): the current row's OLD feature is
outlined in blue and its NEW feature filled in green, with QGIS's own
temporary highlight. It moves with the current row and goes when the window
closes or Compare runs again.</li>
<li><b>Auto pan</b> pans the map to the current row's features when they
are out of view; <b>Auto zoom</b> zooms to them. One or neither, as in
QGIS's form view.</li>
<li><b>Previous change</b> and <b>Next change</b> move to the previous or
next Added, Deleted or Modified row shown, in the table's order. With Auto
pan or Auto zoom on, the map follows.</li>
</ul>
<p>The switches are remembered for the next time.</p>
<p><b>Zoom to selection</b> (also in the right-click menu) selects the
features of the selected rows in the OLD and NEW layers, zooms to them and
flashes them. With <b>Compare geometry</b> ticked, <b>Show on map</b> adds the
geometry that was added (green) and removed (red), and a <b>review point</b>
marks every place that changed (<b>Method</b>: Singlepart matches each part,
Multipart compares whole features). Double-click a changed row to see its
changes on the map.</p>
<h4>Export</h4>
<p>Excel (coloured, as shown) or CSV (plain values) of the visible rows. A
rejected value exports its OLD value; accepted and pending values export the
NEW value. The Decision column records each row's decision.</p>
<p><b>GeoPackage - features</b> writes the features of the visible rows to
one file, one layer per kind (<i>added</i>, <i>deleted</i>, <i>modified</i>,
<i>unchanged</i>), and adds them to the map in a group named after the file.
Every layer has the same fields: <b>CHANGE</b>, <b>DECISION</b> and
<b>CHANGED_FIELDS</b> (the columns that changed, and <i>geometry</i> when the
shape changed), then the table's columns. Each column holds the reviewed
value: NEW, or OLD where the change was rejected (a deleted feature keeps its
OLD values). A column that changed in a modified row is followed by
<b>&lt;name&gt;_OLD</b> with the OLD value (empty where it did not change).
Numbers, dates and yes / no values keep their types. The shape is NEW, or OLD
for deleted features and where a shape value (such as <i>_geom_area</i>) was
rejected, in the NEW layer's CRS.</p>
"""

PLOT_HELP = """
<h3>Data Plot</h3>
<p>Plots made from a layer's records, with the options ArcGIS Pro gives its
charts. Open it from the <b>Data Plot</b> button of the Attribute Table
Studio toolbar, the plugin menu or the <b>Data Plot</b> button of Attribute
Explorer's top bar (its menu lists the plot types; a new plot of that layer
opens with the Explorer's filtered records). Data Plot is separate from Visualize
Statistics (one column of an Attribute Explorer) and from the Pivot Table
chart.</p>
<h4>The window</h4>
<ul>
<li><b>Plots</b> (the list on the left) holds every plot of the project.
Each plot is made from a layer of its own, shown dimmed after its name;
plots of different layers sit in the same list. Click a plot to show it;
rename it (double-click), duplicate, delete or move it with the buttons
above the list. <b>Open in new window</b> shows a plot in a second window,
beside the first.</li>
<li><b>Layer</b> (the first row of Data in the settings card): the layer
the plot is made from, any vector layer with or without geometry. Choosing
another keeps the fields that have the same names there; the others go
back to <i>Choose a field…</i>.</li>
<li><b>New plot</b> makes a plot on the layer of the plot shown (the active
layer when the list is empty); change its layer under Data.</li>
<li><b>Change scope</b>: All records, the Attribute Explorer's filtered records
(open the layer in Attribute Explorer first), Selected records or the
Visible map extent, kept with each plot. The plot follows them: a new
filter, selection, map extent or edit draws it again. Big layers are read
in the background (progress and Cancel in the status bar).</li>
<li>When a plot's layer is removed from the project, the plot stays in the
list, greyed, until you delete it or choose another layer for it under
Data.</li>
<li><b>Plots</b> (top left) hides the list of plots, so the plot takes its
width; click it again to show the list. Every window opens with the list
shown.</li>
<li>The plots are saved in the QGIS project and come back when it opens.
<b>Save plot to file</b> and <b>Load plot from file</b> move a plot to
another project or layer: it is made again on the layer of the plot shown,
and its layer can then be changed under Data.</li>
<li><b>Export</b>: PNG or SVG image, copy the image, or the plotted values
as CSV.</li>
<li>The top row: <b>Plots</b>, then the <b>Edit plot</b> group (Edit plot,
Save edits, Undo, Redo), then <b>Add to plot</b>; at the right <b>Change scope</b>
(its tooltip and its menu show the records of the plot shown), Clear
selection, Export, Help and Dock.</li>
</ul>
<h4>Edit plot</h4>
<p><b>Edit plot</b> changes the look of what is inside the plot and puts
text, lines, arrows and pictures on it. While it is on, the plot and its
settings are frozen: the list, New plot, Change scope and the usual card
wait, and the plot follows its records again when you turn it off.</p>
<ul>
<li>Click a part of the plot to change its look in the card: the canvas
(its colour and transparency), the horizontal or vertical grid lines
(colour, width, dash; Grid lines in Appearance still shows or hides them), a
series (a line's width, dash and point markers; bars' outline, transparency
and width; points' size, transparency and outline), pie slices, trend,
reference, mean, median, standard deviation and normal lines, guides.
Titles, axes, the legend, colours and point shapes are set outside Edit
plot.</li>
<li><b>Add to plot</b>: a <b>Text box</b> (click where it goes; its text, font,
size, colour, bold, italic, underline and alignment, its fill and
transparency, border, dash, rounded corners and padding), a
<b>Horizontal line</b> or <b>Vertical line</b> across the whole plot (click
where it goes; colour, width, dash, transparency), an <b>Arrow</b> (drag
from where it starts to where it points; head at the end, the start or
both) or a <b>Picture</b> (from a PNG, JPG or SVG file, kept inside the
plot).</li>
<li>Objects stay inside the plot and keep their place when the window or
the axes change; they are drawn above the data and below the legend. Drag an
object to move it; its handles set a text box's width, a picture's size and
an arrow's ends. Delete removes the object selected, the arrow keys nudge it
(Shift: 10 px); right-click for Duplicate, Bring to Front, Send to Back and
Delete.</li>
<li><b>Save edits</b> keeps the changes; <b>Undo</b> and <b>Redo</b>
(Ctrl+Z, Ctrl+Y in the plot) step through them. Leaving Edit plot or closing
the window with unsaved changes asks Save, Discard or Cancel.</li>
<li>Exports and plot files carry the look and the objects: a plot file is
the style to reuse, made again on any layer by <b>Load plot from
file</b>.</li>
</ul>
<h4>Selecting</h4>
<p>Click a point, bar or line point to select its records on the layer
(the map and Attribute Explorer follow); <b>Ctrl+click</b> adds; drag a box
around points, or across bars or line points for a range. A click on a
legend entry selects that category or legend class. Records selected
anywhere show in the plot in the project's selection colour (for a Count or
Sum bar, the selected part of the bar). Right-click for <b>Inspect in
Attribute Explorer</b>.</p>
<h4>Settings</h4>
<p>The card on the right holds the plot's settings. <b>Data</b>: the fields
(an <b>X-axis</b> and a <b>Y-axis</b> box wherever the plot type has both)
and the type's own options; <b>Time binning</b> for dates; <b>Statistics on
the chart</b> (trend lines, mean, median and similar lines);
<b>Classification</b> for the heat charts and the data clock; <b>Axes</b>
the bounds (empty for the data's range) and log axes (values of 0 or less
cannot be shown on a log axis); <b>Guides</b> horizontal or vertical lines
at a value, or ranges with a second value, with an optional label;
<b>Summary</b> the numbers of the plot (records, left out, R² and so on);
<b>Appearance</b> the title, axis titles, a description under the plot, the
series colours, the legend, grid and axis lines. The <b>Legend</b> goes
inside the plot at its top right, top left or bottom right corner, right of,
above or under the plot, or is hidden; <b>Automatic</b> puts a legend of
colours (bars, slices, series) right of the plot, and one of lines and
points inside it, in the top corner that hides the least of them.
<b>Transparency</b> lets the plot show through the legend's box (a legend
above or under the plot has no box). Labels are kept short so
the boxes line up (<b>Aggregate</b> for Aggregation, <b>Transform</b> for
Transformation); hover a label for its full name.</p>
<h4>Scatter Plot</h4>
<p>The relationship between number fields. <b>Add Y field</b> plots more Y
fields against the same X, as in the Line chart: each Y field has its own
colour, legend entry and trend line settings. <b>Size by</b> a third number
field makes a bubble plot (NULL draws the smallest point). With one Y field
the points take the colours of the layer's symbology (each in the colour of
its legend class), or one colour. Each Y field's trend line settings sit in a section of their own
under <b>Statistics on the chart</b>: click its header to show or hide them
(closed, the header sums them up). <b>Trend line</b>: Linear, Exponential,
Logarithmic, Power or Polynomial (order 2 to 6). <b>Forward</b> and
<b>Backward</b> forecast the line beyond the data, in X units (a
spreadsheet's periods). <b>Set intercept</b> fixes the trend's value at
X = 0 for linear, polynomial and exponential trends; R² is then worked out
about the intercept, as spreadsheet trend lines do. <b>Show</b> puts the
equation and R² in the legend. In <b>Appearance</b>, each Y field has its
colour and point shape (circle, square, triangle, cross or x); with one Y
field, <b>Shape</b> sets every point's. The exponential, logarithmic and power trends
are fitted on the logarithms, and leave out values of 0 or less. Records with no X or Y value are left
out (counted in the status bar). With many points the plot shades each spot
by the records on it; every record still counts and can be selected.</p>
<h4>Line Chart</h4>
<p>Values along a date or number field. <b>Aggregate</b>: Count (records),
or the Sum, Mean, Median, Minimum or Maximum of one or more numeric fields
(one line each), or <b>Split by</b> a category field (one line per category,
with one numeric field). Dates are grouped by <b>Time binning</b>: an
interval size and unit (Auto from the data's time span), intervals aligned
to the first record, the last record or a reference time, and <b>Trim
incomplete interval</b>. <b>Empty bins</b>: Treat as zero, Connect line or
Break line.</p>
<h4>Bar Chart</h4>
<p>A value per category (text, yes / no or whole numbers; dates are grouped
by Time binning). Aggregate and Split by as for the Line Chart; <b>Bars</b>:
several series side by side, stacked or 100% stacked; sorted by category or by
value. Split by gives the 8 categories with the most records their own
colour; the rest form an exact <b>Other</b> (a mean of Other is the mean of
its records).</p>
<h4>Combo Chart</h4>
<p>Bars and lines over one X axis (categories, numbers or dates grouped by Time
binning). Each <b>series</b> is Count of records or a number field with its
aggregation, shown as a <b>Bar</b> or a <b>Line</b> on the <b>Left y-axis</b>
or the <b>Right y-axis</b>; each axis fits its own series, and one that holds
a bar series starts at 0. <b>Empty bins</b>: Treat as zero or Treat as null.</p>
<h4>Pie Chart</h4>
<p>Shares of a whole: the slices are the categories of a field (records
counted, or a number field summarised) or several number fields (one slice
each), largest first from 12 o'clock. <b>Threshold</b> (grouping threshold) puts the
slices under that share together as an exact Other; <b>Donut hole</b> makes
a donut. A slice must be above 0 to be drawn.</p>
<h4>Histogram</h4>
<p>The distribution of one number field. <b>Bins</b>: Auto is the square
root of the number of records (at most 64), as in ArcGIS Pro. <b>Mean</b>,
<b>Median</b>, <b>± 1 Std. Dev.</b> lines (each with its colour) and the
<b>Normal Distribution Curve</b>. <b>Transform</b>: Logarithmic (natural
logarithm; values of 0 or less left out) or Square root. <b>Split by</b>
draws one small histogram per category on the same bins (<b>Per row</b>:
mini charts per row); <b>Show preview chart</b> adds a larger one: click a small
histogram's title to show it there.</p>
<h4>Box Plot</h4>
<p>The spread of one or more number fields (the Y axis), per category of the
X-axis field when one is chosen. The box runs from the first to the third
quartile with the median across it; with <b>Show outliers</b>, values more
than 1.5 × the interquartile range beyond the box are points and the
whiskers stop at the last value inside, otherwise they reach the minimum and
maximum. With several fields, <b>Standardize values (z-score)</b> puts them
on one scale. Click a box or an outlier to select its records.</p>
<h4>Scatter Plot Matrix</h4>
<p>Every pair of two or more number fields. <b>Lower left</b>: R² values,
shaded by the strength of the relationship (each pair on the records with
both values), scatter plots or nothing; <b>Upper right</b>: scatter plots, a
<b>Preview plot</b> (a larger view of the cell you click) or nothing;
<b>Diagonal</b>: each field's histogram or its name. <b>Trend line</b> adds a
linear trend to each small plot. Drag a box in a plot to select its
records.</p>
<h4>QQ Plot</h4>
<p>Whether a number field follows the normal distribution (its sorted values
against the standard normal quantiles), or whether two fields share a
distribution (<b>Compare</b> with a second field: each field's values at
the same proportions). The <b>Reference line</b> runs through the first and third
quartiles: the points follow it when the distributions agree.
<b>Transform</b>: Logarithmic, Square root, Inverse or Box-Cox (its lambda
worked out to make the field most normal). The normal quantiles and the
Box-Cox lambda come from SciPy when QGIS has it, and from the plugin's own
calculation otherwise (the same numbers). Each point is a record: click or
drag to select.</p>
<h4>Matrix Heat Chart</h4>
<p>A grid of two fields: the <b>X-axis</b> field gives the columns, the
<b>Y-axis</b> field the rows (text, whole numbers, or dates grouped by their
own Time binning); each cell is coloured by its Count of records or the
aggregation of a number field. <b>Classification</b>: Equal interval,
Geometric interval, Natural breaks (Jenks) or Quantile, the number of
<b>Classes</b> and a QGIS colour <b>Ramp</b>. Cells without records stay empty.</p>
<h4>Calendar Heat Chart</h4>
<p>A date field on a calendar (<b>Calendar</b>): <b>Year by month and day of month</b> or
<b>Week by day of week and hour of day</b>; <b>Single</b> pools every year
(or week) into one grid, <b>Sequential</b> draws one per year (or week).
<b>Include leap day</b> keeps 29 February. Colours as in the Matrix Heat
Chart.</p>
<h4>Data Clock</h4>
<p>A date field as a clock: each ring is a longer period (oldest inside),
cut into wedges of a shorter one from 12 o'clock (<b>Rings</b>): Years and Months, Years and
Weeks, Years and Days, Weeks and Days, or Days and Hours (the last week of a
year holds its extra day, two in a leap year). Colours as in the Matrix Heat
Chart.</p>
"""


GENERAL_HELP = """
<h3>Attribute Table Studio</h3>
<p>Four tools in one toolbar: <b>Attribute Explorer</b>, <b>Pivot Table</b>,
<b>Data Plot</b> and <b>Geometry and Table Compare</b>.</p>
<h4>Windows and docking</h4>
<p>Each tool opens in its own window (with its own taskbar entry) and
remembers its size and position. Press the <b>Dock</b> button at the top
right of a tool to dock it into the QGIS main window, and again to undock.
To open a tool docked every time, tick it in <b>Plugins › Attribute Table Studio
› Settings</b>.</p>
<h4>Shortcuts</h4>
<p>All four tools are listed in <b>Settings › Keyboard Shortcuts</b> under
their names. Attribute Explorer proposes <b>Ctrl+Alt+T</b> when no other
command uses it; the normal attribute table shortcut (F6) is not
changed.</p>
<h4>Appearance</h4>
<p>The tools follow the QGIS light or dark theme automatically.</p>
<h4>License</h4>
<p>Attribute Table Studio - Copyright (C) 2026 Irene Jaya. Free software under
the GNU General Public License version 3, with an attribution term (section
7(b)); it comes with no warranty. Works based on it keep the notice
<i>Based on Attribute Table Studio by Irene Jaya</i>. Source code, license
and terms: https://github.com/irenejaya/attribute-table-studio</p>
"""


TOPICS = {
    "explorer": ("Attribute Explorer", icons.EXPLORER, EXPLORER_HELP),
    "chart": ("Visualize Statistics", icons.CHART, CHART_HELP),
    "pivot": ("Pivot Table", icons.PIVOT, PIVOT_HELP),
    "plot": ("Data Plot", icons.PLOT, PLOT_HELP),
    "compare": ("Geometry and Table Compare", icons.COMPARE, COMPARE_HELP),
}


def _topic_icon(name):
    return icons.native(name) if name.startswith("/") else icons.tool(name)


def picture_path(key):
    return os.path.join(HELP_DIR, f"{key}.png")


class _Picture(QWidget):
    """A help picture at its size, or smaller to fit its place (never
    larger)."""

    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.pixmap = QPixmap(path)
        self.missing = self.pixmap.isNull()
        if not self.missing:
            self.pixmap.setDevicePixelRatio(PICTURE_SCALE)
        self.setMinimumSize(120, 60)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def logical_size(self):
        if self.missing:
            return QSize(320, 60)
        return QSize(int(self.pixmap.width() / PICTURE_SCALE),
                     int(self.pixmap.height() / PICTURE_SCALE))

    def sizeHint(self):
        return self.logical_size()

    def shown_size(self):
        size = self.logical_size()
        scale = min(1.0, self.width() / max(size.width(), 1),
                    self.height() / max(size.height(), 1))
        return QSize(int(size.width() * scale), int(size.height() * scale))

    def paintEvent(self, _event):
        p = QPainter(self)
        if self.missing:
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Picture not found")
            return
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        size = self.shown_size()
        p.drawPixmap(0, 0, size.width(), size.height(), self.pixmap)


def badge_pixmap(n, size=20):
    """A red numbered badge, as on the pictures."""
    scale = PICTURE_SCALE
    pix = QPixmap(size * scale, size * scale)
    pix.setDevicePixelRatio(scale)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(BADGE))
    p.drawEllipse(QRectF(0.5, 0.5, size - 1, size - 1))
    font = QFont()
    font.setBold(True)
    font.setPixelSize(11)
    p.setFont(font)
    p.setPen(QColor("#ffffff"))
    p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, str(n))
    p.end()
    return pix


def tab_html(tab):
    """The numbered explanations of a picture tab."""
    rows = []
    for n, item in enumerate(tab.items, 1):
        icon = (f'<img src="icon:{n}" width="16" height="16">&nbsp;'
                if item.icon else "")
        rows.append(
            '<tr><td width="28" valign="top">'
            f'<img src="badge:{n}" width="20" height="20"></td>'
            f'<td valign="top">{icon}<b>{html.escape(item.title)}</b><br>'
            f'{html.escape(item.text)}</td></tr>')
    notes = ""
    if tab.notes:
        notes = ("<p><b>Good to know</b></p><ul>"
                 + "".join(f"<li>{html.escape(n)}</li>" for n in tab.notes) + "</ul>")
    return (f"<p>{html.escape(tab.intro)}</p>"
            '<table cellspacing="0" cellpadding="3" width="100%">'
            + "".join(rows) + "</table>" + notes)


# the picture's share of a tab when it has to be made smaller
ABOVE_SHARE = 0.6               # of the height, picture above the text
BESIDE_SHARE = 0.62             # of the width, picture beside the text


def picture_layout(picture, room):
    """("above" or "beside", the picture's size there) for a picture of
    *picture* size in *room*: the place that shrinks it least."""
    w, h = max(picture.width(), 1), max(picture.height(), 1)
    above = min(1.0, room.width() / w, room.height() * ABOVE_SHARE / h)
    beside = min(1.0, room.width() * BESIDE_SHARE / w, room.height() / h)
    if above >= beside:
        return "above", QSize(int(w * above), int(h * above))
    return "beside", QSize(int(w * beside), int(h * beside))


class _PicturePage(QWidget):
    """A picture and its numbered explanations, above or beside each other
    (whichever shows the picture bigger), with a divider to drag."""

    def __init__(self, tab, metrics, room, parent=None):
        super().__init__(parent)
        self.tab = tab
        self.picture = _Picture(picture_path(tab.key))
        self.text = QTextBrowser()
        self.text.setOpenExternalLinks(True)
        doc = self.text.document()
        for n, item in enumerate(tab.items, 1):
            doc.addResource(QTextDocument.ResourceType.ImageResource,
                            QUrl(f"badge:{n}"), badge_pixmap(n))
            if item.icon:
                pix = _topic_icon(item.icon).pixmap(QSize(32, 32))
                doc.addResource(QTextDocument.ResourceType.ImageResource,
                                QUrl(f"icon:{n}"), pix)
        self.text.setHtml(tab_html(tab))
        self.place, shown = picture_layout(self.picture.logical_size(), room)
        vertical = self.place == "above"
        self.splitter = QSplitter(Qt.Orientation.Vertical if vertical
                                  else Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.picture)
        self.splitter.addWidget(self.text)
        self.splitter.setStretchFactor(0, 1)        # a bigger window: both grow
        self.splitter.setStretchFactor(1, 1)
        if vertical:
            first, total = shown.height() + 4, room.height()
        else:
            first, total = shown.width() + 8, room.width()
        self.splitter.setSizes([first, max(total - first, 200)])
        lay = QVBoxLayout(self)
        lay.setContentsMargins(metrics.margin, metrics.margin, metrics.margin, metrics.margin)
        lay.addWidget(self.splitter, 1)
        if self.picture.missing:
            note = QLabel("(The picture of this tab is missing from the plugin.)")
            note.setObjectName("gtsDim")
            lay.addWidget(note)


class HelpDialog(QDialog):
    """The Help of one tool (*topic*: explorer, chart, pivot, plot, compare): a
    tab per part of the tool, then More details.  *tab* is the tab shown
    first: its number, or the key of a picture tab."""

    def __init__(self, parent=None, tab=0, topic="explorer"):
        super().__init__(parent)
        topic = topic if topic in TOPICS else "explorer"
        self.topic = topic
        theme, metrics = Theme(), Metrics(self.font())
        lay = QVBoxLayout(self)
        lay.setContentsMargins(metrics.margin, metrics.margin,
                               metrics.margin, metrics.margin)
        title, icon, text = TOPICS[topic]
        self.setWindowTitle(f"{title} — Help")
        self.setWindowIcon(_topic_icon(icon))
        self.resize(1180, 820)
        self.tabs = QTabWidget()
        self.pages = []
        room = QSize(1180 - 6 * metrics.margin, 820 - 110)      # a tab's inside
        for page in PAGES.get(topic, []):
            widget = _PicturePage(page, metrics, room)
            self.pages.append(widget)
            self.tabs.addTab(widget, page.title.replace("&", "&&"))
        details = QTextBrowser()
        details.setOpenExternalLinks(True)
        details.setHtml(text + GENERAL_HELP)
        self.details = details
        self.tabs.addTab(details, "More details")
        if isinstance(tab, str):
            keys = [page.key for page in PAGES.get(topic, [])]
            tab = keys.index(tab) if tab in keys else 0
        self.tabs.setCurrentIndex(min(tab, self.tabs.count() - 1))
        lay.addWidget(self.tabs, 1)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.rejected.connect(self.reject)
        box.accepted.connect(self.accept)
        lay.addWidget(box)
        self.setStyleSheet(stylesheet(theme, metrics))
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        # wide enough for every tab (Data Plot has 14) when a large font needs it
        # and the screen has room; otherwise the tab row scrolls, as before
        bar = self.tabs.tabBar()
        bar.ensurePolished()
        need = bar.sizeHint().width() + 2 * metrics.margin + 8
        screen = self.screen() if hasattr(self, "screen") else None
        room = screen.availableGeometry().width() - 40 if screen is not None else 0
        if need > self.width() and room > self.width():
            self.resize(min(need, room), self.height())
