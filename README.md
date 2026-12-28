# ZippyGarage

A World of Tanks PC mod by Anymn that makes the garage interface faster. It only changes the interface and its loading, not gameplay.

Each part is a separate test mod in its own folder, so its effect can be measured separately. The plan is to merge the proven parts into one mod.

| Part | What it does | Version | Client |
|---|---|---|---|
| [garage-return](garage-return) | Hides the garage page while a menu is open and shows it again, instead of rebuilding it | 0.1.0 (test) | 2.4.2.2 (EU) |

## Folder layout

Each part has the same layout as the `.wotmod` package it becomes:

- `meta.xml`: package id, version and description
- `res/scripts/client/gui/mods/`: the Python 2.7 source. The package contains the compiled `.pyc` instead.
- `builds/`: the `.wotmod` files that were tested in the game

## Build

`build.py` needs Python 2.7, the version the game uses:

```
python2.7 -E -s build.py garage-return anymn.zippygarage_garage_return_0.1.0.wotmod
```

A rebuild of 0.1.0 has the same code as the tested file in `builds/`, but not the same hash, because the script uses fixed file times.

## Install and remove

Close the game and copy the `.wotmod` file to `mods/<game version>/` in the game folder. Remove the file to undo the mod.

After a game update, check that the patched client code still exists before using the mod again.

## garage-return 0.1.0

In a first test, the garage page was shown again a median of 11 ms after leaving a menu (9 returns). Before the mod, a return took a median of 714 ms (77 returns). The two were timed slightly differently: the old figure runs until the old screen was removed, the new one until the page was shown.

Known issues and gaps:

- The game logs "Attempt to focus invisible view" errors, probably about the hidden page.
- Switching game mode and playing a battle have not been tested in the game yet.

If the mod hits an error, it switches itself off and the game rebuilds the page as usual. Its log lines in `game.log` start with `ZippyGarage.GarageReturn`.
