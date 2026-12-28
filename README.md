# ZippyGarage

A World of Tanks PC mod by Anymn that makes the garage interface faster. It only changes the interface and its loading. It does not change gameplay, show hidden information or automate anything.

Made for client 2.4.2.2 (EU).

| Part | What it does | Before | With the mod |
|---|---|---|---|
| Garage return | Hides the garage page while a menu is open and shows it again, instead of rebuilding it | 714 ms (77 returns) | 11 ms (9 returns) |
| Vehicle keep | Keeps your vehicle list in memory during a battle and only rebuilds vehicles that changed | 2.1 to 2.2 s | 0.09 s (1 return, from a training room) |
| Menu fade | Shows the service record tabs at once, without their fade-ins of 0.5 to 1 s | | |

The figures are medians from one computer and an account with 1,363 vehicles in the list. They were measured with separate test versions of the parts, before they were merged into this mod. The two garage return figures were timed slightly differently: the old one runs until the old screen was removed, the new one until the page was shown.

## Install and remove

1. Close the game.
2. Copy `anymn.zippygarage_1.0.0.wotmod` to `mods/2.4.2.2/` in the game folder. Remove any older ZippyGarage test files there.

Remove the file to undo the mod. It changes no other files.

After a game update, don't move the file to the new version folder until the mod has been checked against that client.

## When the game does its normal work

- The first login after starting the game builds everything, because nothing is in memory yet.
- The garage page is rebuilt after a battle, a change of game mode or a full data resync.
- All vehicles are rebuilt if shop prices, server settings that affect vehicles or the account changed during the battle. Rented vehicles and vehicles with a rent or trade-in offer are always rebuilt.
- If a part hits an error, it switches itself off until the next game start and the game does that work itself. The other parts keep running.

## Known issues

- The game writes "Attempt to focus invisible view" errors to `game.log` when some menus open. They come with garage return, and no visible effect was found.
- Whether the 0.5 s fade of the Summary and Achievements tabs is fully gone could not be measured, because the game does not log it.
- Changing the game mode while the garage page is hidden was only tested in a simulation.

If something looks wrong, look for lines with `ZippyGarage` in `game.log`. A normal start ends with `version 1.0.0 by Anymn loaded, 3 of 3 parts active`.

## Source

- `res/scripts/client/gui/mods/mod_zippygarage.py`: loads each part separately
- `res/scripts/client/gui/mods/zippygarage/`: one module per part
- `no-fade.css`: the style rule that removes the fade of the Summary and Achievements tabs
- `meta.xml`: package id and version

## Build

`build.py` needs Python 2.7, the version the game uses:

```
python2.7 -E -s build.py C:\Games\World_of_Tanks_EU .
```

The package has to replace one small style file of the game to add the rule in `no-fade.css`. The build reads the original from the installed game, so it is not in this repository. The finished `.wotmod` does contain it (223 bytes, by Wargaming), and the MIT licence does not cover that part.
