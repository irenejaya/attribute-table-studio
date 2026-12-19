# dev-v7 plan: tabs in Attribute Explorer

Several layers' tables in one Attribute Explorer window, one tab per layer,
as ArcGIS Pro's attribute table does. Today each layer opens in a window of
its own (or a dock panel of its own, which QGIS tabs with the others at the
bottom of the map).

Status: round 1 **built** on dev-v7, for version 1.6 (see Round 1 built).
Round 2 is not started.

## Decisions

| Question | Decision |
| --- | --- |
| Default | Tabs in one window. A setting keeps today's way: each layer in its own window |
| One tab per layer | Opening a layer that already has a tab goes to that tab |
| Docking | The whole window docks as one panel, its tabs on top. With more than one Explorer window (after Move to New Window), each docks on its own and QGIS tabs the panels together, as now |
| Dragging a tab out to a new window | Round 2. Round 1 has Move to New Window in the tab's menu |
| Tabs reopening with the project | Not in this update |
| Version | 1.6, on dev-v7 |

## The mock-up

Four made-up layers: Sample parcels (3,000 polygons), Sample roads (420
lines, being edited, one unsaved change), Sample bores (260 points) and Bore
readings (5,200 records, no geometry). Headless QGIS 4.4. The tab row was
drawn above today's Explorer; nothing in the plugin changed.

In a window of its own:

![Tabs in one window, dark](explorer-tabs/window_dark.png)
![Tabs in one window, light](explorer-tabs/window_light.png)

The tab's right-click menu:

![The tab menu, dark](explorer-tabs/menu_dark.png)
![The tab menu, light](explorer-tabs/menu_light.png)

Docked under the map, the tabs on top of the panel:

![Docked, dark](explorer-tabs/docked_dark.png)
![Docked, light](explorer-tabs/docked_light.png)

## The tab row

- **Each tab**: the layer's icon (polygon, line, point or table, as in the
  Layers panel), its name and a close button. The name is shortened at the
  end when long; the tooltip shows the full name, the layer's group path in
  the Layers panel and its number of records.
- **Editing**: a pencil before the icon while the layer is being edited,
  yellow, or orange with unsaved edits, as the Layers panel shows (Sample
  roads in the mock-up).
- **The close button** is a thin grey cross, not the style's red square. It
  brightens on a rounded grey square when the pointer is over it.
- **Spacing**: the cross is as far from the tab's right edge as the icon is
  from its left edge (10 px), with a clear gap after the name (18 px). The
  plugin lays out the tab's contents itself, so every tab has the same
  spacing whatever the style.
- **The current tab** is bold, on the table's background, with an accent
  line along its top.
- **Click** shows that layer's table; **middle-click** or the close button
  closes the tab; **drag** a tab along the row to reorder.
- **Right-click**: Close, Close Others, Close All, Move to New Window.
- **+** after the last tab opens the layer list with a search box and the
  Layers panel's groups (the one Join Table uses) to add a tab. A layer that
  already has a tab goes to its tab.
- **More tabs than fit**: the row scrolls, with arrows at its end. No limit
  on the number of tabs.
- **Keys**: Ctrl+PageDown and Ctrl+PageUp go to the next and previous tab;
  Ctrl+F4 closes the current tab. Ctrl+Tab and Ctrl+Shift+Tab do too in the
  Explorer's own window; docked they stay QGIS's (see Round 1 built).
  Ctrl+W stays New field, as in QGIS's attribute table.

## How it behaves

- **Each tab is today's Explorer**, unchanged: its filters, sort, scope,
  selection, Table / Form / Transposed View, column statistics, Find, Quick
  update and edit session stay with that tab while another is shown.
- **Opening a table** (the toolbar button, the Layers panel menu, F6 when
  that setting is on): the layer's tab if it has one, otherwise a new tab at
  the end of the Explorer window used last. With no Explorer window open, a
  new window.
- **The Layer box** at the top changes the current tab's layer, as now, or
  goes to the chosen layer's tab if it has one (today it raises that layer's
  window).
- **The window title** follows the current tab: "Attribute Explorer —
  Sample parcels".
- **Closing a tab** with unsaved edits asks first, as closing the window
  does now. **Closing the window** asks once, listing the layers with
  unsaved edits.
- **A layer removed** from the project closes its tab; the last tab closing
  closes the window; closing the project closes every tab.
- **Pivot Table, Data Plot and Visualize Statistics** opened from a tab keep
  following that tab's layer, filters and selection, shown or not.
- **Move to New Window** takes the tab, with its filters, sort and unsaved
  edits, into a new Explorer window. That window takes new tabs too when it
  is the one used last.
- **The setting**: Settings, Attribute Explorer, "Open each layer's table
  in" a tab (the default) or its own window. Its own window is today's
  behaviour exactly, with no tab row. A change applies to tables opened
  afterwards; open windows stay as they are.

## What a tab costs

A tab holds what an Explorer window holds now: its records, the column
statistics and the columns kept for fast filters (Settings, Memory for fast
filters, which is set per Explorer). Ten tabs hold what ten windows hold
today. In round 1 a tab not shown still keeps up with its layer, as a
window behind another does today. Round 2 makes those tabs wait and shares
one memory budget across the tabs.

## The build

### Round 1

1. **The tabbed window**: the tab row above a stack of Explorers, one per
   tab. The window and the dock panel hold the whole stack; the dock button,
   the title and the window size work as now.
2. **Opening and closing**: the rules above. The plugin keeps its Explorer
   windows and the tab for each layer (today `plugin.explorers` maps a layer
   to its window).
3. **The tab row**: the icons, pencil, tooltip, menu, +, middle-click,
   reordering and keys.
4. **Move to New Window**.
5. **The setting** (a tab or its own window).
6. **Tests** on QGIS 4.4 then 3.44, Help (a Tabs page with a picture of
   the tab row, and a section on tabs), README, the 1.6 changelog,
   screenshots.

### Round 2

1. Dragging a tab out of the window to make a new one, and between Explorer
   windows.
2. Tabs not shown wait: no reading or redrawing for layer changes until the
   tab is shown, then it catches up.
3. One memory budget for fast filters across all tabs; the tab shown
   longest ago gives back its kept columns first.

## Tests

`tests/qgis/test_explorer_tabs_qgis.py`:

- Several layers open in one window; opening a layer again goes to its tab.
- Each tab keeps its filters, sort, selection, view and scroll position
  when another tab is shown and it is shown again.
- Closing a tab with unsaved edits asks, and Cancel keeps it; closing the
  window lists the layers with unsaved edits.
- Move to New Window keeps the tab's state; new tables open in the window
  used last.
- Docking and undocking keep the tabs and the current tab.
- A layer removed closes its tab; the last tab closes the window; closing
  the project closes all.
- The Layer box changes the current tab's layer, or goes to the layer's
  tab.
- Pivot Table and Data Plot follow their tab's layer while another tab is
  shown.
- The own-window setting behaves as today.
- The keys.
- The buttons sweep (`test_buttons_qgis.py`) covers the tab row, its menu
  and +.

Existing tests and the picture scripts reach a layer's window through
`plugin.explorers` (41 places in six test files and the two picture
scripts). They work unchanged (see Round 1 built).

## Confirmed before round 1

1. **One table open**: the tab row shows with a single tab, so + is there
   and the window looks the same with one table or many.
2. **Ctrl+F4** closes a tab, as Ctrl+W is New field.
3. **New tabs go at the end** of the row.

## Round 1 built

- **Where**: `ui/explorer_tabs.py`. The Explorer window (or its dock panel)
  holds the tab row above a stack of Explorers, each today's Explorer
  unchanged. `plugin.py` keeps the list of Explorer windows, the one used
  last first, and the tab of each layer.
- **Keys**: QGIS already uses Ctrl+Tab (Toggle Panel Visibility) and
  Ctrl+Shift+Tab (Toggle Map Only), so the Explorer takes them only in its
  own window; docked they stay QGIS's. Ctrl+PageDown, Ctrl+PageUp and
  Ctrl+F4 are free in QGIS 3.44 and 4.4 and work docked or not.
- **Old tests unchanged**: `plugin.explorers` still maps a layer to
  something that works as its window did (`panel`, `host`,
  `show_and_raise`, `close`, docking), so the 41 places keep working. One
  check changed: docked, the Explorer is inside the dock panel instead of
  being it.
- **The tab's look**: the pencil, icon and name are drawn, not laid out as
  child widgets (Qt's layout of those went stale when the name or the bold
  changed). Each tab is sized for its own font, bold when shown, and sized
  again when it is shown or hidden. Qt leaves a different gap between a
  tab's name and its cross: about 12 px in Qt 6, 3 px in Qt 5. The window
  measures it when first shown and makes up the rest, so the cross is
  18 px after the name in QGIS 3.44 and 4.4, and 10 px from the tab's right
  edge, as the icon is from its left.
- **Tests**: `test_explorer_tabs_qgis.py` (14 tests, the list above). The
  buttons sweep has a tab row test: both crosses, +, and the four commands
  of a tab's menu.

Timing on made-up GeoPackage layers of 20,000 records (10 fields), headless
in the build container; a desktop will differ:

| | QGIS 4.4 | QGIS 3.44 |
| --- | --- | --- |
| A new tab shows (median, slowest of 10) | 130 ms, 442 ms | 132 ms, 405 ms |
| Its table and statistics ready (median, slowest) | 329 ms, 644 ms | 309 ms, 554 ms |
| Ten tabs opened one after another | 3.6 s | 3.3 s |
| Switching tabs, the window redrawn (median, slowest of 40) | 45 ms, 58 ms | 29 ms, 43 ms |

The slowest open is the first one, which also makes the window.
