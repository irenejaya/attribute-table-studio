# dev-v6 plan: Transposed view in Attribute Explorer (draft)

A third way to see the records in Attribute Explorer, beside Table View and
Form View: the table turned on its side. The fields run down the left and
each record is a column, with its number and tick box at the top, so
several records can be read side by side, as in Form View but together.

Status: **round 1 built** (version 1.5); see *Round 1 built* at the end.

## Decisions

| Question | Decision |
| --- | --- |
| Name | **Transposed View**, in the View menu after Table View and Form View |
| What it does | The same as Table View, except the summary statistics cards: the records, filters, sort, scope, selection, editing (the same editors, edit session and constraint checks), copying, menus, Find and Go to field |
| Filters | A filter set in Table View applies here (it is the same list of records); each field also has its filter box beside its name here, linked to the table's, so a filter set in either view is set in both |
| Version | 1.5, on dev-v6 |

## The idea

```
 #            1             2             3            ...
              [ ]           [x]           [x]
 PARCEL_ID    P-170001      P-170002      P-170003
 LAND_USE     RESIDENTIAL   RESIDENTIAL   RESIDENTIAL
 SCORE_MAX    94.14         34.52         61.02
 OWNER_ID     NULL          NULL          NULL
```

- **The records are the table's**: the same filters, sort, scope and
  Selected only; turning on Selected only and then this view shows the
  selected records side by side.
- **Selection both ways**: a record's tick box selects it on the layer, and
  records selected anywhere are highlighted.
- **The fields are the table's**: a field hidden in the Columns chooser is
  hidden here, in the table's order.
- **The cells look as in the table**: the colours by field type, NULL in
  grey italics, conditional formatting, the mark of an unsaved edit.
- **It looks like Table View** (asked for after the first prototype), as
  it is built from Table View's own parts: its view class (the style sheet,
  the # corner, the grid, the keys), its cell painter (colours by field
  type, NULL in grey italics, the selection, conditional formatting, Find
  and unsaved-edit marks, numbers to the right and text to the left) and
  its left column's tick box and number, turned to run across the top.
  Each record is a stripe, as each row is in the table, and the field names
  down the left have the table's column-name look (bold on the header
  colour).
- **Left out**: the statistics cards and column filters belong to the
  table's column headers and stay there (filters set there still apply);
  Freeze Column has nothing to do here, as the field names always show.

## How it was tested

A prototype outside the plugin (nothing in the tool changed) was added to
the real Attribute Explorer while it ran: a model that turns each (field,
record) cell into the table's (record, field) cell, read from the
Explorer's own record model, a # header with each record's number and tick
box, and the field names down the left. It reads only the records on
screen, as the table does. Made-up GeoPackage tables, headless QGIS 4.4
(Qt 6.11) and 3.44 (Qt 5.15) in this container. Every check compared 200
random cells with the table's: all matched, after filtering and sorting
too.

### 10,000,000 records

| With the view shown | QGIS 4.4 | Longest pause | QGIS 3.44 | Longest pause |
| --- | --- | --- | --- | --- |
| Switch to the view | 0.07 s | 10 ms | 0.14 s | 10 ms |
| Jump to the last record | 0.06 s | 10 ms | 0.06 s | 10 ms |
| 40 jumps across the records | 0.83 s | 54 ms | 0.83 s | 23 ms |
| A filter (559,403 records left) | 2.0 s | 25 ms | 2.3 s | 103 ms |
| A sort | 0.27 s | 59 ms | 0.29 s | 60 ms |
| The filter cleared | 25.9 s | 105 ms | 25.9 s | 153 ms |
| Back to the table | 0.08 s | 10 ms | 0.09 s | 10 ms |

The view itself took no memory to speak of (QGIS 3.44: 80 MB for the record
header of 10 million columns); a filter or a sort took what the table's
own read takes.

Built from Table View's parts (the look above), the view timed the same
on 10,000,000 records (QGIS 4.4): switching 0.07 s, the last record 0.06 s,
40 jumps across 0.81 s, QGIS never pausing for more than 79 ms.

### 1,000,000 records

Switching took 0.07 to 0.10 s, jumping to the last record 0.06 s, a filter
0.24 s and a sort 0.06 s on both versions, QGIS never pausing for more than
80 ms. One run of the sort paused 245 ms; the two runs after it 17 and 18 ms.

### The one limit: Qt adds up the column widths

Qt keeps the total width of all columns in one number that stops at about
2,147 million pixels. Under it, any number of columns is instant: 20,000,000
records with 100 px columns drew in 0.06 s and jumped to the last record in
0.02 s; 14,000,000 (QGIS 4.4) and 17,000,000 (QGIS 3.44) with 120 px columns
too. Over it, Qt freezes: 20,000,000 records with 120 px columns took 118 s
to draw once, QGIS not answering meanwhile.

So the view keeps records x column width under the limit, with room to
spare: the column width narrows for very many records (140 px up to about
14 million records, then less), and past a readable minimum (60 px, about
33 million records) the view says how many records there are and asks for
a filter or Selected only instead of drawing them.

## The build (one round)

1. **The view**: a third page of the Explorer, Table View / Form View /
   the new view in the View menu; the # header (number and tick box per
   record; click, Ctrl+click and Shift+click or drag select as in the
   table's left column), the field names down the left (in the table's
   order, hidden fields hidden), the cells painted as in the table.
2. **Kept in step**: switching keeps the current record in view both ways;
   filters, sorts, scopes, edits made elsewhere and the selection show at
   once; the column width limit above.
3. **Copy and menus**: Ctrl+C copies the framed cell, the right-click menu
   of a record as in the table (Zoom to, Pan to, Flash, Inspect...).
4. **Editing** (if wanted): the field's own QGIS editor in the cell, in the
   same edit session, with the same constraint checks as the table.
5. **Tests** on QGIS 4.4 then 3.44 (the cells against the table's, the
   selection both ways, the switch with unsaved edits, 10,000,000 records,
   the width limit), Help (the Explorer's Overview), README, screenshots,
   changelog.

The table's code stays as it is: the new view reads the table's record
model and does not change it. Only the View menu's switch grows from two
views to three.

## Answers

1. The name: Transposed View.
2. Treated the same as Table View, editing included; the summary statistics
   can stay out; filters from the table's columns apply here.
3. Version 1.5.

## Round 1 built

As decided, with these choices:

- **A module of its own** (`ui/explorer_transposed.py`), made the first
  time the view is chosen, so nothing runs for those who never use it. Its
  model turns each (field, record) cell into the table's (record, field)
  cell; its view is Table View's class with the table's cell painter and
  editors, the table's tick box and number turned to run across the top, and
  the field names in the table's column-name look.
- **In step with the table**: the view keeps the table's current cell and
  first record, so Copy, Find, editing, Go to field and the table's placing
  of records after a filter, sort or edit work here through the table's own
  code. Leaving the view is leaving the table at that cell.
- **Filter boxes beside the names**: the table's filter boxes (the same
  kind, operators and value lists); a filter typed here goes into the
  table's box and filters from there, and the boxes here show the table's
  after every filter, Clear filters or layout change. Their column is 150 px
  wide (asked for after the build, from 220 px, compared at 176 and 150 px):
  more room for the records; a long list of values shows its start.
- **The fields follow the table's columns**: hidden columns are hidden
  here, moved columns move here; a click on a name selects the field, a
  double-click sorts by it, right-click gives the table's field menu without
  the column-only commands (widths, freezing).
- **Find** floats over the view that shows.
- **A layer change** goes back to Table View, as Form View does.
- **Changes to existing code**: the View menu's switch (three views; Form
  View and Table View go through the same code as before), the field menu
  shared with the table, Find's card placement, and a repaint call where the
  table repaints for the selection, selected columns and edit marks.
- **Tests**: `tests/qgis/test_transposed_qgis.py` (9 tests) on QGIS 4.4 and
  3.44; every other suite passes unchanged on both. The test harness now
  starts every run with fresh QGIS settings: a setting saved by an earlier
  run (the statistics strip switched off) had made Explorer tests wait for
  statistics that never came.

Measured on 10,000,000 records (QGIS 4.4 / 3.44): switching 0.09 / 0.21 s,
the last record 0.06 s, 40 jumps across 0.77 / 0.99 s, a filter typed in
its box 2.0 / 2.3 s, a sort 0.23 / 0.26 s; QGIS never paused for more than
98 / 149 ms (the longest while the cleared filter reads every record, as in
the table).

## Round 2: every button as QGIS's attribute table

Asked after the Delete button's error: every button must do what it is
supposed to and not contradict QGIS's attribute table; Undo, Redo and
Delete first. Found by clicking each button the way a person does
(`tests/qgis/test_buttons_qgis.py`) and on 1 and 10 million records:

- Delete left the rows in the table until it was read again (11 s on 10
  million records) and kept counting the deleted features as selected; Undo
  and Redo waited the same. Now the rows leave and return at once (0.15 to
  0.4 s on 10 million), with no new sort: the row index drops the deleted
  rows in place (`core/compact.py`, unit tested with and without numpy).
- Autosize All Columns raised an error and Plotted values as CSV did
  nothing (Qt's `checked` taken as an argument); `tests/test_slots.py`
  now reads the code for any such connection.
- The QGIS parity changes and the deliberate differences are in
  [QGIS_PARITY.md](QGIS_PARITY.md).
