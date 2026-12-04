# Timing (TIME)
On the server the mod puts a timer on the scripts that run every frame: every vehicle and placeable
specialization call, every other mod's update, the mission's updateables and the game's systems and managers.
Each timer adds its time to a total per script for the frame, so a freeze line (see FRZ) can name the script that
took the most. The timers change nothing else: every timed function still runs with the same arguments.

## Vehicle and placeable scripts
- **TIME-001** Every call of SpecializationUtil.raiseEvent with listeners for the event runs each listener's
  function once, in the listeners' order, with the object and the event's arguments, and times each one; an event
  without listeners goes to the game's own raiseEvent unchanged.
- **TIME-004** The timer goes on SpecializationUtil.raiseEvent once per game session, however often a map is loaded,
  so a self-hosted game that loads another savegame doesn't stack a second timer on it.
- **TIME-002** Each specialization and event has its own total: two specializations listening to one event, or one
  specialization's two events, are counted apart; one specialization's event on several objects is one total.
- **TIME-003** Such a total is named `vehicle/placeable Class:event (object) - owner`, where object is the
  object's configFileNameClean, else its getName(), else "?", and owner is the owner and place of the object
  whose single call took the longest (TIME-010 to TIME-012); `(slowest one)` follows when the total has more than
  one call. A slow single call (TIME-050) is named the same way, without `vehicle/placeable` in front.

## Owner and place
- **TIME-010** The owner part starts with the farm of getOwnerFarmId(): the farm's name from the farm manager when
  it has a name, otherwise `Farm <id>`; nothing when the object has no getOwnerFarmId or no farm id.
- **TIME-011** The driver is read from the object's root vehicle (rootVehicle when it is a table, else the object
  itself): `AI helper` while an AI helper drives it; the player's name (getControllerName) while a player controls
  it; `<name> + AI helper` for both; `no driver` when it can be controlled but neither is true; nothing when it
  can't be controlled and no AI helper drives it. The driver follows the farm after ` / `.
- **TIME-012** The place is added when the object's rootNode is a node (not 0) that exists and the game has a
  farmland manager: `Field <field name>` (the farmland id when the field has no name) on a farmland with a field,
  `farmland <id>` on a farmland without one, `off-field` outside every farmland. Owner and place are joined with
  ` - `.

## Mod update scripts
- **TIME-020** For every loaded mod except this one, every table in the mod's environment that has its own update
  function and its own loadMap or deleteMap (a mod event listener) gets its update timed, once per table, named
  `mod <ModName>: <name in the environment>:update`. loadMap logs how many it timed (PKG-012).
- **TIME-021** A map loaded later in the same session doesn't time a mod's update again (no timer inside a timer);
  its loadMap log still counts every mod update script that is timed (PKG-012).

## Updateables and managers
- **TIME-030** Every updateable of the mission is timed: the entry's `object` when it has one, otherwise the entry
  itself, otherwise its key. An updateable added later through the mission's addUpdateable is timed too, and the
  game's addUpdateable still runs with the same arguments.
- **TIME-031** Of the mission's systems (environment, aiSystem, vehicleSystem, placeableSystem, itemSystem,
  handToolSystem, foliageSystem, growthSystem, trafficSystem, economyManager, slotSystem, guidedTour,
  husbandrySystem, playerSystem, weedSystem, snowSystem, stoneSystem, fieldGroundSystem, aiMessageManager,
  productionChainManager) and the global managers (g_missionManager, g_densityMapHeightManager, g_treePlantManager,
  g_farmManager, g_fieldManager, g_farmlandManager, g_npcManager, g_soundManager, g_animationManager,
  g_effectManager, g_achievementManager, g_collectiblesManager), each one that exists and has an update function is
  timed. The mission itself and the mod's own table are never timed, an object without an update is left alone,
  and no object is timed twice here (another mod's event listener: TIME-034). When the game has no mission at map
  load, no updateable, system or manager is timed.
- **TIME-032** A timed object runs its own update, or, when it has none of its own, its class's update looked up
  at each call (a later hook on the class still runs), with the same arguments.
- **TIME-033** Such a total is named `<source>: <Class>:update`. The source is `mod <ModName>` when the update
  function's file lies in a mods folder (without `.zip`), `base game` when the file is in the game's dataS, and
  `base game?` otherwise, also when the game has no debug library to tell the file. The class is the name ClassUtil gives the object, else the global name of its class
  table, else where it was found (`updateable`, `mission.<system>`, the manager's global name).
- **TIME-034** Another mod's event listener (TIME-020) that is also an updateable, now or added later, keeps only
  its mod listener's timer: it is not timed again as an updateable nor counted among the updateables/managers, and
  its time counts once under the mod listener's name.

## Frame totals
- **TIME-040** A timed call adds its own time, its time less the timed calls inside it, to its script's total for
  the frame and counts one call, so nested calls are never counted twice.
- **TIME-041** The frame's watched time is the sum of the timed calls that were not inside another timed call.
- **TIME-042** Every update of the mod on the server starts a new frame: totals, call counts and the watched time
  of earlier frames don't count.
- **TIME-043** The frame's biggest total is the script with the most time in the frame; there is none when no
  script reached 1 ms.
- **TIME-044** A timed call that stops with a script error passes the error on unchanged and adds nothing to the
  totals. The calls after it in that frame still add to their totals but not to the watched time (they count as
  inside the failed call); from the next frame on the watched time counts normally again.

## Slow calls
- **TIME-050** A single timed call (a whole call, inner calls included) of 40 ms or more is remembered when it is
  slower than the one already remembered, with its name, time and the Lua memory it added.
- **TIME-051** A single timed call that added 100,000 KB of Lua memory or more is logged at once:
  `[ServerLagWatch] <name> added N MB of Lua memory in one call (M ms)`, name in the server's language. Memory is
  only measured when the game gives a Lua memory readout.
- **TIME-052** The remembered slow call is forgotten after every freeze and every 60,000 ms of server frame time
  (FRZ-030), so an old slow call is not blamed for a later freeze.
- **TIME-053** The server's first update of a map (FRZ-002) forgets the remembered slow call before it looks for a
  freeze, so a slow call made while the map loaded, or before an earlier map was unloaded in the same session, is
  never named as the culprit of a freeze.
