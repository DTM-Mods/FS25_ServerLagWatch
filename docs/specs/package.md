# Mod package (PKG)
What the mod ships, what its docs promise, and what happens when a map is loaded and unloaded. The mod only measures
and reports: on the server it puts timers on the game's functions when a map loads, and a player's game only shows
the messages.

## modDesc and files
- **PKG-001** modDesc.xml has descVersion 116, the author "DTM Mods, PropaineX", the English title "Server Lag
  Watch", the icon `icon_serverLagWatch.dds`, supports multiplayer, reads its texts from
  `translations/translation`, and loads the one script `scripts/ServerLagWatch.lua`.
- **PKG-002** The modDesc description is in the same 27 languages as the translations (TXT-001).
- **PKG-003** Every file the mod loads ships with it: the script, the icon and the 27 translation files.
- **PKG-004** The numbers the README, the English modDesc description and the screenshot captions state are the
  script's: a quarter of a second (0.25 s) is the 250 ms freeze limit, 3 seconds is the 3,000 ms heartbeat wait,
  27 languages are the translation files, and the example "300 ms in 20 calls" is what the English text gives
  for 300 ms in 20 calls.

## Loading and unloading a map
- **PKG-010** Loading the script registers the mod's event listener and the three network events
  (`ServerLagEvent`, `ServerSaveEvent`, `ServerHeartbeatEvent`).
- **PKG-011** On a player's game (not the server) loading a map hooks nothing: raiseEvent, saveSavegame and the
  file writers stay the game's own, and the mod's update only runs the save and lag messages (no heartbeat, no
  freeze lines).
- **PKG-012** On the server loading a map puts on all timers and hooks (TIME, SAVE) and logs
  `[ServerLagWatch] Watching N mod update scripts, M updateables/managers and all vehicle/placeable scripts.
  Freeze threshold 250 ms. Lua memory readout available (X MB now).`, with `not available` when the game gives
  no Lua memory readout.
- **PKG-013** Unloading the map stops the watching: no more freeze lines, saves and file writes go straight to
  the game, and a running or waiting save, both screen messages, the last heartbeat, the last update's time
  (FRZ-002) and the last notification's time (FRZ-023) are forgotten. The timers
  on the scripts (TIME) stay in place, so a call that adds 100,000 KB of Lua memory or more is still logged
  (TIME-051).
