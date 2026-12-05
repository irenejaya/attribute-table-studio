# Attribute Explorer and QGIS's attribute table

What each Explorer command does next to the same command of QGIS's
attribute table (QGIS 3.44 source: `qgsattributetabledialog.cpp/.ui`,
`qgisapp.cpp`, `qgsdualview.cpp`, `qgsattributetableview.cpp`), checked in
dev-v6 (1.5) after the user asked that every button "does what its
supposed to and does not contradict with QGIS attribute table".

## Found and fixed in this round

| Command | Before | Now (as QGIS) |
|---|---|---|
| Delete selected (button, Del key, menu) | The rows stayed until the table was read again: about 1.5 s on 1 million records, 11 s on 10 million (Delete looked as if it had not worked). The count kept the deleted features as "selected (hidden)" and Delete stayed enabled, because QGIS takes deleted features out of the selection without its selection signal. 1.4 did the same. | The rows leave at once (0.05 s on 1 million, 0.15 s on 10 million), the place in the table is kept, the count and the buttons follow the layer. |
| Undo / Redo of a delete | The rows came back after the rescan (about 11 s on 10 million). | Back at once (0.15 to 0.4 s on 10 million) while the table shows every record in feature id order; a filtered or sorted table places them with its rescan. |
| Delete question | The Explorer's own question every time. | QGIS's: features on other layers deleted by relations ask once; otherwise "n feature(s) are about to be deleted" with QGIS's own "Don't show this message again" (`askToDeleteFeatures`, shared with QGIS). |
| Delete Feature (right-click a cell) | Missing. | Added, as QGIS's cell menu. |
| Select All Features, Invert Selection, Ctrl+A | Acted on the shown (filtered) records; whole-layer variants were separate. | Act on the whole layer; *Select Shown Features* and *Invert Selection of Shown Features* show while filtered. |
| Reload | Enabled while editing. | Greyed out while editing (QGIS's Reload is). |
| Add | Always the table. | Follows QGIS's last add method (`attributeTableLastAddFeatureMethod`): the table or the form. |
| New field / delete field | The layer's display name was left empty, or pointing at a deleted field. | A new field becomes the display name when there is none; deleting that field resets it. |
| Shortcuts | Ctrl+E, Ctrl+R, Ctrl+Shift+A, Ctrl+J, Ctrl+P, Ctrl+W, Ctrl+L, Ctrl+I did nothing. | QGIS's attribute table keys; docked, Ctrl+J, Ctrl+P and Ctrl+Shift+A go to the main window, as with QGIS's docked table. |
| View > Autosize All Columns (and the column menu's) | Stopped with an error (since before 1.4): Qt's `checked` was taken as the list of columns. | Works. |
| Data Plot > Export > Plotted values as CSV… | Did nothing: Qt's `checked` was taken as the file name. | Asks for the file. |
| Delete, Cut, Copy, Paste buttons | TypeError (found by the user after the GDAL guard, fixed in d4836b5). | Work; covered below. |

## Already the same as QGIS (checked)

Save edits (commits and stays editing; a failed save keeps the edits),
Discard, Stop editing (Save / Discard / Cancel), Undo / Redo of cell edits,
Cut (copy, then delete as one undo step), Copy, Paste, Zoom / Pan to
selection, Deselect, Select by expression / by value, Filter by Form, the
scopes (all, selected, visible on map, failing constraints, edited and new),
Field Calculator (QGIS's own dialog), Multi edit, Quick update (all /
filtered / selected, QGIS's conversion and measurements).

## Deliberate differences (asked of the user)

- **Ctrl+F**: Find and Replace here; Filter by Form in QGIS (Filter by Form
  is in View ▾).
- **Ctrl+C**: copies the framed cell here; the selected rows in QGIS
  (Ctrl+Shift+C here).
- **Sorting**: double-click a column name here (a click selects the
  column); a click in QGIS.
- **Columns**: the Explorer keeps its own column layout with the layer;
  QGIS uses the layer's attribute table configuration.
- **Copy Features**: QGIS's table copies only the shown columns; QGIS's
  clipboard is not reachable from Python, so the Explorer's Copy (QGIS's
  `copySelectionToClipboard`) copies every field.

## How it is kept

- `tests/qgis/test_buttons_qgis.py` clicks every shown, enabled button and
  triggers every menu command (the right-click menus too) of the Explorer
  (read only, editing, Transposed View, Form View, docked), Visualize
  Statistics, Pivot Table and its chart, Data Plot and Compare, with every
  dialog closed as it opens; none may raise an error. It also checks what
  Undo, Redo, Save, Discard, Add, Cut, Copy, Paste, Select, Deselect and
  Zoom do.
- `tests/test_slots.py` reads the code and fails on any button or menu
  command connected to a method that would take Qt's `checked` as an
  argument.
- `tests/qgis/test_editing_qgis.py` `test_07c` checks Delete, Undo and Redo
  leave and return the rows at once, in feature id order and sorted, and in
  the Transposed View.
