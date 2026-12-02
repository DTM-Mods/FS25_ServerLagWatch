# Server save (SAVE)
Every time the server saves the game, every player sees big red "SERVER SAVE" letters (see SCR) until the save is
done. The game's save code is watched from the outside: FSBaseMission.saveSavegame starting is the start, and the
save is done once that call has returned and the game's save steps and file writes have been quiet for a while.
The server log gets a line for every step and every slow file write, so it shows how the game really saves.

## Start
- **SAVE-001** When FSBaseMission.saveSavegame is called on the server while the mod is watching, the save starts:
  the log says `[ServerLagWatch] Server save started`, every player is sent "saving", and on a self-hosted game the
  host's message goes up. A call while a save is already running starts no second one.
- **SAVE-002** The game's own saveSavegame runs with the same arguments and its results are returned. The log then
  says `saveSavegame call took N ms` and `Save breakdown: system saves A ms, file writes B ms in N calls,
  everything else C ms, Lua memory +M MB`, where A is the time in save steps (SAVE-030), B and N the file writes
  outside save steps (SAVE-031), C the rest of the call (never below 0), and the memory part only appears when
  the game gives a Lua memory readout.
- **SAVE-003** The saveSavegame call counts in the frame totals and as a slow call (TIME-050), named
  `game save (saveSavegame)`, so a freeze caused by the save names it.

## Saves that freeze the server
- **SAVE-010** A saveSavegame call of 250 ms or more marks the server's saves as blocking; the first time, the log
  says `Saving froze the server in one go: next saves start 500 ms after the message`.
- **SAVE-011** Once saves block, a save on a dedicated server sends "saving" to the players first and runs the
  game's save 500 ms later, from the server's update, with the original arguments (log `Running the waiting save
  (message sent)`); a saveSavegame call while a save waits does nothing, and while a save waits the running save
  doesn't end. A self-hosted game always saves at once.
- **SAVE-012** A save still waiting when the game closes (FSBaseMission.delete) runs right away (log `Running the
  waiting save (game closing)`) and the save then ends with the reason "game closing", before the game's own delete
  runs.

## End
- **SAVE-020** The save is done once saveSavegame has returned and no save step or file write ran for 2,000 ms:
  the log says `Server save finished after X s (done)`, every player is sent "done", and on a self-hosted game the
  host's message comes down (SAVE-040).
- **SAVE-021** A save that hasn't ended 300,000 ms after it started is ended anyway, with the reason "time limit".
- **SAVE-022** When the game's saveSavegame stops with a script error, the next server update logs the error
  `[ServerLagWatch] Game save failed, see the error above in the log` and counts the call as returned, so the
  message comes down as usual (SAVE-020) and later saves are watched again.
- **SAVE-023** While the mod isn't watching (after the map is unloaded), and for a saveSavegame called from inside
  the game's own save, saveSavegame only runs the game's save. A player's game (not the server) doesn't hook
  saveSavegame at all.

## Save steps and file writes
- **SAVE-030** The save steps ItemSystem, VehicleSystem, PlaceableSystem, HandToolSystem and AISystem `.save` are
  timed while a save runs, and each is logged `Save step <Class>.save at +T ms took D ms`, with
  ` (after saveSavegame returned)` when it ran after the call returned. Their time is the "system saves" of the
  breakdown. Outside a save they run unchanged, and they always return the game's results.
- **SAVE-031** Every global function whose name starts with `save` (the engine's file writers) is timed while a
  save runs: a write outside a save step adds to the breakdown's file writes, and a write of 5 ms or more is
  logged `Save write <function>(<file>) at +T ms took D ms`. Outside a save they run unchanged, and they always
  return the game's results. The hooks are logged as `Timing N save* file functions during saves`.
- **SAVE-032** A file write is named by its first argument that tells the file: an XML file id opened through
  createXMLFile or loadXMLFile (whose file name is remembered when the id isn't 0), a text with a `/` or ending in
  an extension, or a table with a `filename`; with none of these, by the function's name alone. createXMLFile and
  loadXMLFile still return the game's id.
- **SAVE-033** The save hooks go on the game's classes once per game session, however often a map is loaded. When
  the game has no FSBaseMission.saveSavegame, the log warns `FSBaseMission.saveSavegame not found, no server save
  message` and the rest of the mod still loads.

## On the player's screen
- **SAVE-040** A player who is sent "saving" by the server shows the "SERVER SAVE" letters; "done" takes them down,
  but not before they showed for 2,000 ms of game time. A "done" without letters up does nothing.
- **SAVE-041** A player takes the letters down after 600,000 ms when the "done" never arrives.
