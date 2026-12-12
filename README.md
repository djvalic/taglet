# Taglet

A Kiln OS plugin that prints name tags. Type a name, pick a template, and
the printer makes it: a gift tag with To and From, a door sign, a keychain,
a round ornament or a desk label. Gift tags and door signs can have a
holiday theme. On a printer with more than one filament the plate, the
letters and the decorations can each have their own colour.

The plugin makes the G-code itself, so you don't need a slicer. You can also
download the tag as a 3MF (one part per colour) or as STL files to slice
it yourself.

Needs Kiln OS with plugin API 1.22 or newer. It is made for any printer
Kiln OS runs on (`"devices": ["*"]`). It runs on both Klipper hosts
(klippy and kiln-host): it uses only macros and a Moonraker component.

## Using it

1. Switch it on: `ENABLE_PLUGIN NAME=taglet ROOT=1`, or in the plugin list.
   `ROOT=1` is for its one root script, which takes the Mainsail menu entry
   out when the plugin is switched off.
2. Open the page: **Taglet** in Mainsail's menu, or run `TAGLET` in
   Fluidd's console for the link. The page is at `/server/taglet/ui`
   on the printer's address (`http://<printer-ip>/server/taglet/ui`).
3. Pick what you are making, then a theme if you want one (gift tag and
   door sign).
4. Type the words. In the first box, one name per line makes one tag per
   name, side by side on the bed.
5. Pick the size, the font, how far the letters stand up, and the border,
   hole or mounting.
6. Pick the colours: **One colour**, or **More colours** (plate, letters,
   From line, decoration) from the loaded filaments.
7. Check the preview (top view, 3D, or where the tags go on the bed), then
   press **Print** and confirm. **Save to the printer** only uploads the
   file. The downloads are under the preview.

The files go to `gcodes/taglet/`. Nothing starts without the confirm,
and never while a print is running.

## Templates

| Template | Sizes | Notes |
| --- | --- | --- |
| Gift tag | 60 x 30, 76 x 38, 90 x 45 mm | Ribbon hole. To in large letters; From smaller (at most three quarters of To's height). The words "To" and "From" can be left out. Themed shapes are 50, 62 or 76 mm across |
| Door sign | 120 x 40, 150 x 50, 180 x 60 mm | A name and an optional second line. Two countersunk screw holes, or a flat back for tape. Themes go in the corners |
| Keychain or bag tag | 50 x 16, 60 x 20, 75 x 24 mm | Hole for a key ring |
| Round ornament | 60, 75, 90 mm | Hanging hole; a second line for a year |
| Desk or locker label | 80 x 20, 100 x 25, 130 x 32 mm | No holes |
| Candy cane | 80, 100, 120 mm tall | A cane with a hook, raised slanted stripes (the decoration colour; the page picks a white plate, red stripes and a green or red name from the loaded slots) and the name on a bar across the shaft. The bar is as long as the name needs (at most 74, 92, 110 mm), so a short name makes a narrow cane; each tag in a batch fits its own name. Hanging hole at the top of the hook |

The letters are fitted to the space: long names get smaller letters. Small
words have a floor that follows the nozzle: capitals of at least 4.5 mm
with a 0.4 mm nozzle and 6 mm with a 0.6 (and big enough for strokes two
lines wide in the font). The words "To" and "From" and the From line grow
inside the tag to reach it (the From line stays smaller than To); when
they can't, the page says so before printing and names the size that
fits. It also warns when strokes are thinner than one printed line, and
when the font's gaps between strokes (Sniglet's are very narrow) come out
narrower than one line and would fill in.

Fonts (bundled, SIL Open Font License): Lilita One (bold, rounded), Archivo
Black (heavy, plain), Patua One (slab serif), Sniglet ExtraBold (soft and
round).

## Holiday themes

A theme is a plate shape for the gift tag, a raised decoration, or both.
On a door sign the theme's decoration goes in the four corners. The
Christmas tree has its star on the tip, the ribbon hole through it.

A decoration can have accents, such as holly's berries. In more than one
colour the page offers them in the plate's colour (one layer tall,
printed on the first raised layer while the plate's filament is still
loaded, so they cost no colour change) or in the letters' colour (raised
like the letters, printed with them); with one colour they are part of
the decoration. The preview, the thumbnail and the 3MF and STL downloads show
them with the plate.

| Holiday | Themes |
| --- | --- |
| Christmas | Christmas tree, Star, Bauble, Holly, Snowflake border |
| Birthday | Balloon, Present, Cake, Star burst, Confetti |
| Hanukkah | Star of David, Menorah, Dreidel, Gelt coin, Candle border |
| Valentine's Day | Heart, Two hearts, Love letter, Round with heart, Heart border |
| Easter | Egg, Painted egg, Bunny, Flower, Carrot border |
| Mother's Day | Flower, Tulip, Heart, Butterfly, Flower border |
| Father's Day | Tie, Bow tie, Medal, Star, Star border |
| Halloween | Pumpkin, Bat, Ghost, Moon, Candy corn border |
| Wedding or anniversary | Rings, Heart, Bell, Diamond, Heart border |
| Baby shower or new baby | Cloud, Moon and star, Footprints, Rattle, Baby clothes |
| Graduation | Cap, Diploma, Star, Book, Star border |
| Thanksgiving | Leaf, Acorn, Pumpkin, Turkey, Leaf border |
All the artwork is simple shapes drawn in code for this plugin
(`python/taglet_lib/themes.py`). Every part of a decoration is at least
about 1 mm wide at the smallest size it is used, so a 0.4 mm nozzle prints
it. The list of holidays is data (`HOLIDAYS` in `themes.py`): adding a
holiday or a theme is adding an entry.

## Colours

**More colours** is offered when the printer has more than one filament:

- The plugin's `multicolor.cfg` part (`plugin.json` `"parts"`) loads only
  on a printer with filament lanes or more than one tool
  (`requires_any: [["filament.lanes", "tool.multi"]]`). Kiln's plugin
  manager decides that at each start from the printer's features. The part
  holds a macro (`_TAGLET_MULTI`) that does nothing itself: the page
  reads its presence as "this printer can change colours".
- At least two filaments must be loaded with their material set.
- Without an IFS, each lane's tool needs its tool change macro (`T0`,
  `T1`, ...).

Otherwise the page says why and prints in one colour.

The plate prints first, in its colour. The letters, border and decorations
stand on top of it (0.6, 1.0 or 1.4 mm), so the colour changes only on
those top layers: one change for plate then letters. When the letters,
the From line or the decoration have different colours, they share the
same top layers, and the printer changes colour on each of those layers:
the page warns about that.

On a printer with an IFS the file maps each tool to its slot
(`IFS_MAP_TOOL`), as Kiln's slicer profiles do. A slot counts as loaded
when its entry sensor sees filament, when the filament is parked in its
tube (`loaded_channels`, Kiln's IFS on Klipper firmware) or when it is the
slot in the nozzle. On other printers the file uses `T0`, `T1`, ... as the
lanes are mapped (`lane_data`).

## Purging colour changes

Taglet follows the purge setting the printer already has and never
changes it (no `SAVE_VARIABLE` in its files). The page says which method a
print will use and why.

| The printer | Who purges | What Taglet prints |
| --- | --- | --- |
| IFS, purge mode `use_trash_on_print` 1 or not set (or the nopoop plugin off) | the printer, in its purge box | the tags only |
| IFS, `use_trash_on_print` 0 (prime tower) | the printer only primes, over the print position | the tags and a purge tower; each change happens over the tower |
| IFS, `use_trash_on_print` 2 (the file purges) | the printer only primes in the box | the tags and a purge tower |
| no IFS (tool changer, lanes) | nobody: there is no purge box | the tags and a purge tower |

The purge mode is read from the printer: `[ifs] purge_mode_variable`
(the nopoop plugin sets it to `use_trash_on_print`) and that save
variable's value.

The purge tower:

- stands beside the tags, at least 10 mm from them and 8 mm from the bed's
  edges (the tags move over to make room when they need to); the page
  shows it in the "On the bed" view;
- is as tall as the tags: it prints on every layer, with walls and a light
  fill, solid on the first layer;
- has one strip per colour change on a layer; right after a change the new
  colour fills its strip solid, which takes the purge;
- holds 80 mm³ per change by default (20-400 mm³, set on the page): one
  layer of a strip holds that much. At 0.2 mm layers that is about
  21 x 21 mm for one change per layer, wider for more;
- is at least 12 mm on each side;
- is not a labelled object: Kiln's prime at the print position (mode 0)
  refuses spots near a labelled object, and the head goes to the tower
  before each change.

Each file is checked before it is saved: every colour change over the
tower and followed by filament on it.

## How it prints

- `PRINT_START BED= EXTRUDER= TOOL=` and `PRINT_END`, like Kiln's slicer
  profiles: the printer heats, homes, levels and purges as it is set up.
- Temperatures from the slot (or the material's usual ones when the slot
  names none), within the printer's limits.
- Layer height half the nozzle size (0.2 mm for 0.4 mm). Line width 1.125 x
  the nozzle. Two walls round the plate and one round the letters, solid
  bottom and top, 20 % fill in between, solid letters.
- The fill lines end where OrcaSlicer ends them (the inner wall's inside
  edge, less a 15 % overlap), so the top has no gaps along the walls. A
  wall stops a tenth of the nozzle short of where it started.
- Against strings: PLA retracts 1.4 mm at 35 mm/s (Kiln OS's AD5X slicer
  profile). Every travel that leaves a part retracts and lifts the nozzle
  0.4 mm; travels inside a part retract when longer than 1 mm. Each letter
  (and each piece of a decoration) is printed whole before the nozzle
  moves to the nearest next one. On the raised parts the nozzle wipes
  back over the last line while it retracts (on by default; a page
  switch). Travel moves go at 400 mm/s, within the printer's limit.
- Ironing (on by default for the plate and the letters, a choice per part
  on the page): right after a part's top layer, in its colour, the nozzle
  goes over the top again with lines 0.375 x the nozzle apart (0.15 mm
  for 0.4, 0.225 mm for 0.6) at 12 % flow, 60 mm/s on the plate and
  30 mm/s on the letters. The whole plate top is ironed (a band round the
  letters only left shiny halos), or only a 3 mm band round the letters
  when asked (faster), before the colour change to the letters. The page
  shows the time it adds; the time estimate includes it.
- After a colour change: the purge box swap leaves the filament pulled
  back as far as the printer's `purge_gcode` retracts it last (Kiln OS:
  3 mm), so the first line puts exactly that back. The first part after
  the change is the biggest letter, never a small label word, and it
  starts with its fill: the nozzle first wipes along the fill's first
  lines (not printing), so whatever the swap left on it ends up inside
  the letter, under its own lines.
- Every tag is its own object (`EXCLUDE_OBJECT_DEFINE`): one can be
  cancelled in a batch.
- The tags are placed in the middle of the bed, from the printer's axis
  limits.
- Each file is read back before it is saved (`check.py`): every move on
  the bed, layers one height apart, temperatures in range, the tool map,
  `PRINT_START` and `PRINT_END`, and that ironing puts down only a trickle
  and stays on the part it irons.

## Developing

The logic is plain Python in `python/taglet_lib`, with no Moonraker or
Klipper imports. `moonraker/components/taglet.py` is the glue.

```
python3 tools/dev_server.py [PORT] [--printer ifs|lanes|single]
```

serves the page with a stand-in printer at
`http://localhost:8766/server/taglet/ui`. Files go to `.dev/gcodes`;
nothing prints.

Tests:

```
python3 -m unittest discover -s tests
KILN_TOOLS=<kiln-os>/tools python3 tests/test_plugin.py
<kiln-os>/tools/check_plugin.py --official .
```

`KILN_TOOLS` lets the plugin test load the plugin through Kiln's plugin
manager on a stand-in AD5X and a stand-in printer with one filament.

## Licence

GPLv3 (LICENSE). The fonts are under the SIL Open Font License, each with
its licence in `fonts/` (THIRD-PARTY.md).
