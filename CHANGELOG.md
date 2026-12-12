# Changelog

## 0.1.3

- After Print or Save to the printer, a button leads back to the printer's page: "Back to Mainsail" or "Back to Fluidd", whichever the printer shows (the page you came from when that was the printer's own).

## 0.1.2

- The decoration's top is ironed too by default (its top lines showed on a print); the colour change purge is unchanged. Untick "the decoration" under ironing to leave it out.

## 0.1.1

- Ironing irons the white (plate) at 30 mm/s with 15 % flow, like the letters: at 60 mm/s the top lines still showed on a whole plate.
- The test page (tools/dev_server.py) can be opened from a phone: TAGLET_DEV_BIND=0.0.0.0.

## 0.1.0

- First release: a page (Mainsail menu, `TAGLET` for the link) that
  makes name tags as G-code, prints or saves them, and downloads them as
  3MF or STL.
- Templates: gift tag (To and From, From smaller), door sign (screw holes
  or flat back), keychain, round ornament, desk or locker label; three
  sizes each; one name per line for a batch.
- Holiday themes for gift tags and door signs: Christmas, Birthday,
  Hanukkah, Valentine's Day, Easter, Mother's Day, Father's Day,
  Halloween, Wedding or anniversary, Baby shower or new baby, Graduation,
  Thanksgiving, five themes each.
- One colour, or more on a printer with filament lanes or more than one
  tool (plugin API 1.22 `parts`): plate, letters, From line and decoration
  each from their own slot, the colour changes on the top layers only.
- Four bundled fonts (SIL Open Font License).
- Colour changes are purged the way the printer is set up
  (`use_trash_on_print`, read, never changed): in the purge box, or on a
  purge tower beside the tags when the printer only primes or has no purge
  box. The page says which, and why.
- From the first real print (0.6 mm nozzle): ironing of the plate's top
  and the letters' tops (on by default, a choice per part, in the time
  estimate); fewer strings (PLA retracts 1.4 mm, every travel off a part
  retracts and lifts, one letter at a time, an optional wipe); small words
  grow to the capitals the nozzle prints cleanly, or the page names a
  bigger size; no dotted line inside the plate's edge on the top.
- Christmas tree: the star sits on the tip as a topper, the ribbon hole
  through it; the text keeps clear of a raised border on shaped tags.
- Holly's berries print in the plate's colour (one layer, no extra colour
  change); a motif can mark such accents. The tree's To and From lines
  each have their own space on the tree, and two lines of text always
  keep at least 1.5 mm apart.
- Ironing takes a few minutes, not twenty: wider spacing (0.375 x the
  nozzle), 60 mm/s on the plate, and the plate ironed in a band round the
  letters unless "all of the plate" is ticked. A note when the font's
  gaps (Sniglet) are too narrow to print at the size.
- Candy cane template: a cane with raised stripes and the name on a bar.
  The bar is as long as the name needs (each tag in a batch its own), so
  the page shows the cane's height; a name too long for the longest bar
  gets smaller letters and a note when they print small.
- From the second print: the whole plate is ironed by default; after a
  colour change the first line puts back exactly what the purge box swap
  retracted (3 mm), the biggest letter goes first, from its fill, after
  a wipe on the spot it covers; wipe on retract on by default for the
  raised parts, travel at 400 mm/s. The page chooses the colour of
  holly's berries (plate or letters).
