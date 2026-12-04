"""Timing (docs/specs/timing.md, TIME): what the server times, the frame totals, slow calls and their names."""
from harness import check, new_game, test, translations

OTHER_MOD = r"""
g_modIsLoaded.FS25_Other = true
g_modIsLoaded.FS25_NoEnv = true
FS25_Other = {
    Listener = newUpdater(1/32, {loadMap = function() end}),
    Closer = newUpdater(1/64, {deleteMap = function() end}),
    Helper = newUpdater(1/64),
    Inherited = setmetatable({loadMap = function() end}, {__index = {update = function() end}}),
    number = 5,
}
FS25_Other.Alias = FS25_Other.Listener
helperUpdate = FS25_Other.Helper.update
FS25_ServerLagWatch = {Own = newUpdater(0, {loadMap = function() end})}
ownUpdate = FS25_ServerLagWatch.Own.update
"""


# --- vehicle and placeable scripts ------------------------------------------------------------------------------

@test
def spec_events_run_every_listener_in_order():
    game = new_game()
    game.run("""
        specA = newSpec("SpecA", {onUpdate = 1/128})
        specB = newSpec("SpecB", {onUpdate = 1/128})
        veh = newVehicle("tractor", {onUpdate = {specA, specB}})
        r = {SpecializationUtil.raiseEvent(veh, "onUpdate", 16, "x")}
        SpecializationUtil.raiseEvent(veh, "onDraw", 1, 2, 3)
        SpecializationUtil.raiseEvent({}, "onUpdate", 1)
    """)
    calls = [(c.spec, c.event, c.n, c.arg) for c in game.ev("specCalls").values()]
    check(calls == [("SpecA", "onUpdate", 2, 16), ("SpecB", "onUpdate", 2, 16)],
          f"TIME-001 each listener runs once, in order, with the event's arguments: {calls}")
    check(game.ev("specCalls[1].object == veh and specCalls[2].object == veh"), "TIME-001 the listener gets the object")
    raw = [(e.eventName, e.n) for e in game.ev("rawEvents").values()]
    check(raw == [("onDraw", 3), ("onUpdate", 1)],
          f"TIME-001 events without listeners go to the game's raiseEvent unchanged: {raw}")
    check(game.ev("rawEvents[1].object == veh"), "TIME-001 the game's raiseEvent gets the same object")


@test
def spec_hook_goes_on_once_per_session():
    game = new_game()
    game.run("hooked = SpecializationUtil.raiseEvent; ServerLagWatch:deleteMap(); ServerLagWatch:loadMap('map')")
    check(game.ev("SpecializationUtil.raiseEvent == hooked"),
          "TIME-004 a second map load doesn't put a second timer on raiseEvent")
    game.run("""
        specA = newSpec("SpecA", {onUpdate = 1/128})
        veh = newVehicle("tractor", {onUpdate = {specA}})
        SpecializationUtil.raiseEvent(veh, "onDraw", 1)
    """)
    check(game.ev("#rawEvents") == 1, "TIME-004 an event without listeners still reaches the game's raiseEvent once")


@test
def each_spec_and_event_has_its_own_total():
    game = new_game()
    culprit = game.culprit_of("""
        specA = newSpec("SpecA", {onUpdate = 1/64})
        specB = newSpec("SpecB", {onUpdate = 1/32})
        veh = newVehicle("tractor", {onUpdate = {specA, specB}})
        SpecializationUtil.raiseEvent(veh, "onUpdate")
    """)
    check(culprit == "vehicle/placeable SpecB:onUpdate (tractor), 31 ms in 1 call",
          f"TIME-002 two specializations on one event are counted apart: {culprit}")
    culprit = game.culprit_of("""
        specC = newSpec("SpecC", {onUpdate = 1/128, onPostUpdate = 1/32})
        veh = newVehicle("tractor", {onUpdate = {specC}, onPostUpdate = {specC}})
        SpecializationUtil.raiseEvent(veh, "onUpdate")
        SpecializationUtil.raiseEvent(veh, "onUpdate")
        SpecializationUtil.raiseEvent(veh, "onPostUpdate")
    """)
    check(culprit == "vehicle/placeable SpecC:onPostUpdate (tractor), 31 ms in 1 call",
          f"TIME-002 one specialization's two events are counted apart: {culprit}")
    culprit = game.culprit_of("""
        specD = newSpec("SpecD", {onUpdate = 1/128})
        small = newVehicle("small", {onUpdate = {specD}}); small.cost = 1/64
        big = newVehicle("big", {onUpdate = {specD}}); big.cost = 1/32
        other = newVehicle("other", {onUpdate = {specD}}); other.cost = 1/128
        SpecializationUtil.raiseEvent(small, "onUpdate")
        SpecializationUtil.raiseEvent(big, "onUpdate")
        SpecializationUtil.raiseEvent(other, "onUpdate")
    """)
    check(culprit.endswith(", 54 ms in 3 calls"),
          f"TIME-002 one specialization's event on several objects is one total: {culprit}")
    check(culprit == "vehicle/placeable SpecD:onUpdate (big) (slowest one), 54 ms in 3 calls",
          f"TIME-003 the object with the longest single call is named, with (slowest one): {culprit}")
    culprit = game.culprit_of('SpecializationUtil.raiseEvent(small, "onUpdate"); SpecializationUtil.raiseEvent(small, "onUpdate")')
    check(culprit == "vehicle/placeable SpecD:onUpdate (small) (slowest one), 31 ms in 2 calls",
          f"TIME-003 (slowest one) from two calls on: {culprit}")


@test
def spec_call_names():
    game = new_game()
    game.run("""
        function name(obj) return ServerLagWatch.localize(ServerLagWatch.describeSpecCall("SpecA", "onUpdate", obj)) end
    """)
    check(game.ev('name({configFileNameClean = "plow", getName = function() return "Plow 3000" end})') ==
          "SpecA:onUpdate (plow)", "TIME-003 the object is its configFileNameClean first")
    check(game.ev('name({getName = function() return "Plow 3000" end})') == "SpecA:onUpdate (Plow 3000)",
          "TIME-003 else its getName()")
    check(game.ev("name({})") == "SpecA:onUpdate (?)", "TIME-003 else ?")
    check(game.ev("ServerLagWatch.describeSpecCall('SpecA', 'onUpdate', nil)") == "SpecA:onUpdate",
          "TIME-003 without an object only Class:event")
    culprit = game.culprit_of("""
        farms[2] = {name = "Green Acres"}
        specA = newSpec("SpecA", {onUpdate = 1/32})
        veh = newVehicle("tractor", {onUpdate = {specA}})
        veh.getOwnerFarmId = function() return 2 end
    """ + 'SpecializationUtil.raiseEvent(veh, "onUpdate")')
    check(culprit == "vehicle/placeable SpecA:onUpdate (tractor) - Green Acres, 31 ms in 1 call",
          f"TIME-003 a total is named vehicle/placeable Class:event (object) - owner: {culprit}")
    game.run('specA.onSlow = newSpec("x", {onSlow = 1/16}).onSlow; veh.eventListeners.onSlow = {specA}')
    game.run('ServerLagWatch.worst = nil; SpecializationUtil.raiseEvent(veh, "onSlow")')
    check(game.ev("ServerLagWatch.localize(ServerLagWatch.worst.name)") == "SpecA:onSlow (tractor) - Green Acres",
          "TIME-003 a slow single call is named the same way, without vehicle/placeable")


@test
def owner_farm_driver_and_place():
    game = new_game()
    game.run("""
        function name(obj) return ServerLagWatch.localize(ServerLagWatch.describeSpecCall("S", "e", obj)) end
        farms[2] = {name = "Green Acres"}
        farms[3] = {name = ""}
        nodes[5] = {10, 0, 20}
        nodes[6] = {30, 0, 40}
        nodes[7] = {50, 0, 60}
        nodes[0] = {10, 0, 20}  -- even if the engine said node 0 existed, 0 is no node
        FARMLAND_AT = function(x, z)
            if x == 10 then return {id = 7, field = {name = "14"}} end
            if x == 30 then return {id = 8, field = {}} end
            if x == 50 then return {id = 9} end
            return nil
        end
        tractor = {getIsAIActive = function() return false end, getIsControlled = function() return true end,
            getControllerName = function() return "John" end}
        both = {getIsAIActive = function() return true end, getIsControlled = function() return true end,
            getControllerName = function() return "John" end}
        aiOnly = {getIsAIActive = function() return true end}
        parked = {getIsAIActive = function() return false end, getIsControlled = function() return false end,
            getControllerName = function() return "John" end}
        emptyName = {getIsControlled = function() return true end, getControllerName = function() return "" end}
        noName = {getIsControlled = function() return true end}
        function obj(farmId, root, node)
            local o = {configFileNameClean = "plow", rootVehicle = root, rootNode = node}
            if farmId ~= false then o.getOwnerFarmId = function() return farmId end end
            return o
        end
    """)
    cases = [
        ("obj(2, tractor, 5)", "S:e (plow) - Green Acres / John - Field 14",
         "TIME-010 TIME-011 TIME-012 farm name / player - Field <name>"),
        ("obj(3, both, 6)", "S:e (plow) - Farm 3 / John + AI helper - Field 8",
         "TIME-010 TIME-011 TIME-012 Farm <id> for a nameless farm, name + AI helper, the farmland id for a nameless field"),
        ("obj(4, aiOnly, 7)", "S:e (plow) - Farm 4 / AI helper - farmland 9",
         "TIME-010 TIME-011 TIME-012 a farm without entry is Farm <id>, AI helper, farmland <id> without a field"),
        ("obj(false, parked, 99)", "S:e (plow) - no driver",
         "TIME-010 TIME-011 TIME-012 no getOwnerFarmId: no farm; controllable, not driven: no driver; a missing node: no place"),
        ("obj(nil, emptyName, 0)", "S:e (plow) - no driver",
         "TIME-010 TIME-011 TIME-012 no farm id: no farm; an empty controller name is no driver; node 0: no place"),
        ("obj(2, noName, nil)", "S:e (plow) - Green Acres / no driver",
         "TIME-011 controlled without getControllerName is no driver"),
        ("obj(false, 'not a table', 5)", "S:e (plow) - Field 14",
         "TIME-011 TIME-012 rootVehicle that isn't a table: the object itself, which can't be controlled: no driver part"),
    ]
    for expr, expected, message in cases:
        got = game.ev(f"name({expr})")
        check(got == expected, f"{message}: {got!r}")
    got = game.ev("name({configFileNameClean = 'plow', rootNode = 1})")
    check(got == "S:e (plow)", f"TIME-012 a node that doesn't exist adds no place: {got!r}")
    game.run("nodes[1] = {0, 0, 0}")
    got = game.ev("name({configFileNameClean = 'plow', rootNode = 1})")
    check(got == "S:e (plow) - off-field", f"TIME-012 outside every farmland: off-field: {got!r}")
    got = game.ev("name({configFileNameClean = 'plow', getIsControlled = function() return false end})")
    check(got == "S:e (plow) - no driver", f"TIME-011 the object is its own root vehicle: {got!r}")
    game.run("g_farmlandManager = nil")
    got = game.ev("name(obj(2, tractor, 5))")
    check(got == "S:e (plow) - Green Acres / John", f"TIME-012 without a farmland manager no place: {got!r}")
    game.run("g_farmManager = nil")
    got = game.ev("name(obj(2, tractor, 5))")
    check(got == "S:e (plow) - Farm 2 / John", f"TIME-010 without a farm manager: Farm <id>: {got!r}")


# --- mod update scripts -----------------------------------------------------------------------------------------

@test
def other_mods_updates_are_timed():
    game = new_game(setup=OTHER_MOD)
    check(game.logged("Watching 2 mod update scripts,") is not None,
          f"TIME-020 two listeners timed, each table once: {game.logs()}")
    check(game.ev("FS25_Other.Helper.update == helperUpdate"), "TIME-020 a table without loadMap/deleteMap is left alone")
    check(game.ev("rawget(FS25_Other.Inherited, 'update') == nil"), "TIME-020 an inherited update is left alone")
    check(game.ev("FS25_ServerLagWatch.Own.update == ownUpdate"), "TIME-020 this mod's own tables are left alone")
    culprit = game.culprit_of("FS25_Other.Listener:update(16)")
    check(culprit in ("mod FS25_Other: Listener:update, 31 ms in 1 call", "mod FS25_Other: Alias:update, 31 ms in 1 call"),
          f"TIME-020 named mod <ModName>: <name>:update: {culprit}")
    calls = game.ev("FS25_Other.Listener.calls")
    check(len(calls) == 1 and calls[1].dt == 16 and game.ev("FS25_Other.Listener.calls[1].self == FS25_Other.Listener"),
          "TIME-020 the mod's update runs once with the same arguments")
    culprit = game.culprit_of("FS25_Other.Closer:update(16)")
    check(culprit == "mod FS25_Other: Closer:update, 15 ms in 1 call", f"TIME-020 a listener with only deleteMap: {culprit}")


@test
def a_later_map_load_does_not_time_mod_updates_again():
    game = new_game(setup=OTHER_MOD)
    game.run("timedOnce = FS25_Other.Listener.update; ServerLagWatch:deleteMap(); clearLogs(); ServerLagWatch:loadMap('map')")
    check(game.ev("FS25_Other.Listener.update == timedOnce"), "TIME-021 the second map load puts no timer around the timer")
    check(game.logged("Watching 2 mod update scripts,") is not None,
          f"TIME-021 PKG-012 the log still counts both timed listeners: {game.logs()}")
    game.update()
    game.run("FS25_Other.Listener:update(16)")
    check(game.ev("ServerLagWatch.touchedCount") == 1, "TIME-021 one timer, so one total in the frame")
    game.update(300)
    check(game.freeze() is not None and game.freeze()[1].endswith(":update, 31 ms in 1 call"),
          f"TIME-021 and its time once: {game.freeze_line()}")


# --- updateables and managers -----------------------------------------------------------------------------------

@test
def updateables_are_timed():
    game = new_game(setup="""
        upA = newUpdater(1/64); upB = newUpdater(1/64); upC = newUpdater(1/64); upD = newUpdater(1/32)
        plain = {}
        originals = {upA.update, upB.update, upC.update, upD.update}
        g_currentMission.updateables = {{object = upA}, upB, [upC] = true, plain}
    """)
    check(game.logged("Watching 0 mod update scripts, 3 updateables/managers") is not None,
          f"TIME-030 the three updateables are counted: {game.logs()}")
    check(game.ev("upA.update ~= originals[1] and upB.update ~= originals[2] and upC.update ~= originals[3]"),
          "TIME-030 the entry's object, the entry itself and the key are timed")
    check(game.ev("plain.update == nil"), "TIME-031 an object without an update is left alone")
    game.run("g_currentMission:addUpdateable(upD, 'extra')")
    check(game.ev("upD.update ~= originals[4]"), "TIME-030 an updateable added later is timed")
    check(game.ev("#added == 1 and added[1].object == upD and added[1].extra == 'extra'"),
          "TIME-030 the game's addUpdateable still runs with the same arguments")
    culprit = game.culprit_of("upD:update(16)")
    check(culprit == "base game?: updateable:update, 31 ms in 1 call", f"TIME-030 TIME-033 the added one is timed: {culprit}")
    check(game.ev("#upD.calls == 1 and upD.calls[1].dt == 16 and upD.calls[1].self == upD"),
          "TIME-032 its own update runs once with the same arguments")


MISSION_SYSTEMS = ["environment", "aiSystem", "vehicleSystem", "placeableSystem", "itemSystem", "handToolSystem",
                   "foliageSystem", "growthSystem", "trafficSystem", "economyManager", "slotSystem", "guidedTour",
                   "husbandrySystem", "playerSystem", "weedSystem", "snowSystem", "stoneSystem", "fieldGroundSystem",
                   "aiMessageManager", "productionChainManager"]
GLOBAL_MANAGERS = ["g_missionManager", "g_densityMapHeightManager", "g_treePlantManager", "g_farmManager",
                   "g_fieldManager", "g_farmlandManager", "g_npcManager", "g_soundManager", "g_animationManager",
                   "g_effectManager", "g_achievementManager", "g_collectiblesManager"]


@test
def systems_and_managers_are_timed():
    lines = ["orig = {}"]
    for field in MISSION_SYSTEMS:
        lines.append(f"g_currentMission.{field} = newUpdater(1/64); orig.{field} = g_currentMission.{field}.update")
    for name in GLOBAL_MANAGERS:
        lines.append(f"{name} = newUpdater(1/64, {name}); orig.{name} = {name}.update")
    lines.append("missionUpdate = function() end; g_currentMission.update = missionUpdate")
    game = new_game(setup="\n".join(lines))
    check(game.logged("Watching 0 mod update scripts, 32 updateables/managers") is not None,
          f"TIME-031 every system (20) and manager (12) with an update is timed: {game.logs()}")
    for field in MISSION_SYSTEMS:
        check(game.ev(f"g_currentMission.{field}.update ~= orig.{field}"), f"TIME-031 mission.{field} is timed")
    for name in GLOBAL_MANAGERS:
        check(game.ev(f"{name}.update ~= orig.{name}"), f"TIME-031 {name} is timed")
    check(game.ev("g_currentMission.update == missionUpdate"), "TIME-031 the mission itself is never timed")
    culprit = game.culprit_of("g_currentMission.weedSystem:update(16)")
    check(culprit == "base game?: mission.weedSystem:update, 15 ms in 1 call",
          f"TIME-033 a system without a class is named after its mission field: {culprit}")
    culprit = game.culprit_of("g_npcManager:update(16)")
    check(culprit == "base game?: g_npcManager:update, 15 ms in 1 call",
          f"TIME-033 a manager without a class is named after its global: {culprit}")


@test
def no_mission_no_updateables():
    game = new_game(setup="g_npcManager = newUpdater(1/64); origNpc = g_npcManager.update; g_currentMission = nil")
    check(game.logged("Watching 0 mod update scripts, 0 updateables/managers") is not None
          and game.ev("g_npcManager.update == origNpc"),
          f"TIME-031 without a mission at map load nothing is timed, not even the global managers: {game.logs()}")


@test
def a_mod_listener_that_is_also_an_updateable():
    game = new_game(setup="""
        g_modIsLoaded.FS25_Other = true
        FS25_Other = {Listener = newUpdater(1/32, {loadMap = function() end})}
        g_currentMission.updateables = {FS25_Other.Listener}
    """)
    check(game.logged("Watching 1 mod update scripts, 0 updateables/managers") is not None,
          f"TIME-034 the listener is not counted among the updateables: {game.logs()}")
    game.run("timedOnce = FS25_Other.Listener.update; g_currentMission:addUpdateable(FS25_Other.Listener)")
    check(game.ev("FS25_Other.Listener.update == timedOnce"),
          "TIME-034 it keeps only the mod listener's timer, also when it is added as an updateable later")
    game.update()
    game.run("FS25_Other.Listener:update(16)")
    check(game.ev("ServerLagWatch.touchedCount") == 1, "TIME-034 one timer, so one total in the frame")
    game.update(300)
    culprit = game.freeze()[1]
    check(culprit == "mod FS25_Other: Listener:update, 31 ms in 1 call",
          f"TIME-034 its time counts once, under the mod listener's name: {culprit}")
    check(game.freeze()[2] == 31, f"TIME-034 and once in the watched time: {game.freeze_line()}")
    check(game.ev("#FS25_Other.Listener.calls") == 1, "TIME-034 its update runs once")


@test
def an_object_found_twice_is_timed_once():
    game = new_game(setup="""
        env = newUpdater(1/64); g_currentMission.environment = env; g_currentMission.updateables = {env}
    """)
    check(game.logged("Watching 0 mod update scripts, 1 updateables/managers") is not None,
          f"TIME-031 an updateable that is also mission.environment counts once: {game.logs()}")
    culprit = game.culprit_of("env:update(16)")
    check(culprit.endswith(", 15 ms in 1 call"), f"TIME-031 and is timed once, not nested: {culprit}")


@test
def the_mod_itself_is_never_timed():
    game = new_game()
    game.run("own = ServerLagWatch.update; ServerLagWatch.wrapUpdate(ServerLagWatch, 'x')")
    check(game.ev("ServerLagWatch.update == own"), "TIME-031 the mod's own table is never timed")
    game.run("u = newUpdater(1/64); first = ServerLagWatch.wrapUpdate(u, 'x'); w = u.update; again = ServerLagWatch.wrapUpdate(u, 'x')")
    check(game.ev("first == true and again == false and u.update == w"), "TIME-031 no object is timed twice")
    game.run("g_currentMission.updateables = {}; g_currentMission:addUpdateable(ServerLagWatch)")
    check(game.ev("ServerLagWatch.update == own"), "TIME-031 not even when it is added as an updateable")


@test
def class_updates_are_looked_up_at_each_call():
    game = new_game(setup="""
        Cls = {}
        Cls.update = function(self, dt) classCalls = (classCalls or "") .. "old" end
        obj = setmetatable({}, {__index = Cls})
        g_currentMission.updateables = {obj}
    """)
    check(game.ev("rawget(obj, 'update') ~= nil"), "TIME-032 the timer sits on the object")
    game.run("Cls.update = function(self, dt, x) newSelf, newDt, newX = self, dt, x; NOW = NOW + 1/32 end")
    culprit = game.culprit_of("obj:update(16, 'x')")
    check(game.ev("newSelf == obj and newDt == 16 and newX == 'x' and classCalls == nil"),
          "TIME-032 the class's update is looked up at each call (a later hook runs) with the same arguments")
    check(culprit == "base game?: Cls:update, 31 ms in 1 call",
          f"TIME-033 the class is the global name of its class table: {culprit}")


@test
def names_from_source_and_class():
    game = new_game(setup=r"""
        local function made(chunk)
            return loadstring("return function(self) NOW = NOW + 1/32 end", chunk)()
        end
        FooManager = {update = made("@C:/Users/me/Documents/My Games/FarmingSimulator2025/mods/FS25_Foo.zip/scripts/Foo.lua")}
        fooObj = setmetatable({}, {__index = FooManager})
        BarSystem = {update = made("@C:\\Users\\me\\Documents\\My Games\\FarmingSimulator2025\\mods\\FS25_Bar\\Bar.lua")}
        barObj = setmetatable({}, {__index = BarSystem})
        Environment = {update = made("@dataS/scripts/environment/Environment.lua")}
        envObj = setmetatable({}, {__index = Environment})
        Hidden = {update = made("@C:/elsewhere/Hidden.lua")}
        hiddenObj = setmetatable({}, {__index = Hidden})
        hiddenClassName = "FromClassUtil"
        ClassUtil = {getClassNameByObject = function(o) if o == hiddenObj then return hiddenClassName end return "" end}
        plainObj = {update = made("@dataS/scripts/Plain.lua")}
        g_currentMission.updateables = {fooObj, barObj, envObj, hiddenObj, plainObj}
    """)
    expected = {
        "fooObj": ("mod FS25_Foo: FooManager:update", "TIME-033 a mod in a zip: mod <ModName> without .zip; class from its global"),
        "barObj": ("mod FS25_Bar: BarSystem:update", "TIME-033 a mod in a folder, Windows path"),
        "envObj": ("base game: Environment:update", "TIME-033 a file in dataS is base game"),
        "hiddenObj": ("base game?: FromClassUtil:update", "TIME-033 an unknown file is base game?, the class from ClassUtil"),
        "plainObj": ("base game: updateable:update", "TIME-033 no class: where it was found"),
    }
    for obj, (name, message) in expected.items():
        culprit = game.culprit_of(f"{obj}:update()")
        check(culprit == name + ", 31 ms in 1 call", f"{message}: {culprit}")


@test
def no_debug_library_is_base_game_unknown():
    game = new_game(setup=r"""
        Environment = {update = loadstring("return function(self) NOW = NOW + 1/32 end", "@dataS/scripts/environment/Environment.lua")()}
        envObj = setmetatable({}, {__index = Environment})
        g_currentMission.updateables = {envObj}
        debug = nil
    """)
    culprit = game.culprit_of("envObj:update()")
    check(culprit == "base game?: Environment:update, 31 ms in 1 call",
          f"TIME-033 without a debug library the file can't be told: base game?: {culprit}")


# --- frame totals -----------------------------------------------------------------------------------------------

@test
def nested_calls_count_once():
    game = new_game()
    game.run("""
        outerSpec = newSpec("Outer", {onUpdate = 1/128})
        innerSpec = newSpec("Inner", {onInner = 1/64})
        innerObj = newVehicle("inner", {onInner = {innerSpec}})
        outerObj = newVehicle("outer", {onUpdate = {outerSpec}}); outerObj.inner = innerObj
    """)
    game.update()
    game.run('SpecializationUtil.raiseEvent(outerObj, "onUpdate")')
    totals = {}
    for i in range(1, int(game.ev("ServerLagWatch.touchedCount")) + 1):
        entry = game.ev(f"ServerLagWatch.touched[{i}]")
        totals[entry.className] = (entry.ms, entry.n)
    check(totals == {"Outer": (7.8125, 1), "Inner": (15.625, 1)},
          f"TIME-040 the outer call counts only its own time, the inner one its whole time: {totals}")
    game.update(300)
    _, culprit, watched, _ = game.freeze()
    check(culprit == "vehicle/placeable Inner:onInner (inner), 15 ms in 1 call",
          f"TIME-040 the inner call is the biggest total: {culprit}")
    check(watched == 23, f"TIME-041 the watched time is the outer call's whole time, the inner not added again: {watched}")


@test
def watched_time_sums_top_level_calls():
    game = new_game()
    game.run("""
        s = newSpec("S", {onUpdate = 1/64})
        a = newVehicle("a", {onUpdate = {s}}); b = newVehicle("b", {onUpdate = {s}})
        u = newUpdater(1/32); ServerLagWatch.wrapUpdate(u, "u")
    """)
    game.update()
    game.run('SpecializationUtil.raiseEvent(a, "onUpdate"); SpecializationUtil.raiseEvent(b, "onUpdate"); u:update()')
    game.update(300)
    check(game.freeze()[2] == 62, f"TIME-041 15.6 + 15.6 + 31.3 ms of top-level calls: {game.freeze_line()}")


@test
def every_update_starts_a_new_frame():
    game = new_game()
    game.run('s = newSpec("S", {onUpdate = 1/64}); a = newVehicle("a", {onUpdate = {s}})')
    game.update()
    game.run('SpecializationUtil.raiseEvent(a, "onUpdate")')
    game.update()
    game.run('SpecializationUtil.raiseEvent(a, "onUpdate")')
    game.update(300)
    _, culprit, watched, _ = game.freeze()
    check(culprit == "vehicle/placeable S:onUpdate (a), 15 ms in 1 call",
          f"TIME-042 the earlier frame's call is not in the total: {culprit}")
    check(watched == 15, f"TIME-042 nor in the watched time: {watched}")


@test
def no_total_under_one_ms():
    game = new_game()
    game.run('s = newSpec("S", {onUpdate = 1/1024}); a = newVehicle("a", {onUpdate = {s}})')
    culprit = game.culprit_of('SpecializationUtil.raiseEvent(a, "onUpdate")')
    check(culprit == "unknown", f"TIME-043 a 0.98 ms total is no biggest total: {culprit}")
    culprit = game.culprit_of('a.cost = 2/1024; SpecializationUtil.raiseEvent(a, "onUpdate")')
    check(culprit == "vehicle/placeable S:onUpdate (a), 1 ms in 1 call", f"TIME-043 a 1.95 ms total is: {culprit}")
    game.update()
    game.run('a.cost = 1/128; SpecializationUtil.raiseEvent(a, "onUpdate"); b = newVehicle("b", {onUpdate = {newSpec("T", {onUpdate = 1/64})}}); SpecializationUtil.raiseEvent(b, "onUpdate")')
    check(game.ev("culpritName()") == "vehicle/placeable T:onUpdate (b)", "TIME-043 the biggest total is the one with the most time")


@test
def a_script_error_inside_a_timed_call():
    game = new_game()
    game.run("""
        bad = {className = "Bad", onUpdate = function(object) NOW = NOW + 1/64; error("boom", 0) end}
        badObj = newVehicle("bad", {onUpdate = {bad}})
        s = newSpec("S", {onUpdate = 1/32})
        a = newVehicle("a", {onUpdate = {s}})
    """)
    game.update()
    game.run('ok, err = pcall(SpecializationUtil.raiseEvent, badObj, "onUpdate")')
    check(game.ev("ok == false and err == 'boom'"), "TIME-044 the error passes on unchanged")
    game.run('SpecializationUtil.raiseEvent(a, "onUpdate")')
    game.update(300)
    _, culprit, watched, _ = game.freeze()
    check(culprit == "vehicle/placeable S:onUpdate (a), 31 ms in 1 call",
          f"TIME-044 the failed call adds nothing to the totals, the call after it adds to its own: {culprit}")
    check(watched == 0, f"TIME-044 the call after the failed one is not in that frame's watched time: {watched}")
    game.run('SpecializationUtil.raiseEvent(a, "onUpdate")')
    game.update(300)
    check(game.freeze()[2] == 31, f"TIME-044 from the next frame on the watched time counts again: {game.freeze_line()}")


# --- slow calls -------------------------------------------------------------------------------------------------

@test
def slow_calls_from_40_ms():
    game = new_game()
    game.run('s = newSpec("S", {onUpdate = 40/1024}); a = newVehicle("a", {onUpdate = {s}})')
    game.run('SpecializationUtil.raiseEvent(a, "onUpdate")')
    check(game.ev("ServerLagWatch.worst == nil"), "TIME-050 a 39.1 ms call is not remembered")
    game.run('a.cost = 41/1024; SpecializationUtil.raiseEvent(a, "onUpdate")')
    check(game.ev("ServerLagWatch.worst ~= nil and ServerLagWatch.worst.ms == 41000/1024"),
          "TIME-050 a 40.04 ms call is remembered with its time")
    check(game.ev("ServerLagWatch.worst.name") == "S:onUpdate (a)", "TIME-050 with its name")
    game.run('a.cost = 1/16; SpecializationUtil.raiseEvent(a, "onUpdate"); a.cost = 1/20; SpecializationUtil.raiseEvent(a, "onUpdate")')
    check(game.ev("ServerLagWatch.worst.ms") == 62.5, "TIME-050 only a slower call replaces the remembered one")
    check(game.ev("ServerLagWatch.worst.kb == nil"), "TIME-050 no memory without a readout")
    game.run("MEM_KB = 1000; a.cost = 1/8; a.alloc = 3072; SpecializationUtil.raiseEvent(a, 'onUpdate')")
    check(game.ev("ServerLagWatch.worst.kb") == 3072, "TIME-050 the Lua memory the call added is remembered")
    game.run("ServerLagWatch.worst = nil; u = newUpdater(1/16, {alloc = 1024}); ServerLagWatch.wrapUpdate(u, 'u'); u:update()")
    check(game.ev("ServerLagWatch.worst.ms == 62.5 and ServerLagWatch.worst.kb == 1024"),
          "TIME-050 timed updates are remembered too, with their memory")
    check(game.ev("ServerLagWatch.localize(ServerLagWatch.worst.name)") == "base game?: u:update",
          "TIME-050 under the update's name")


@test
def outer_call_is_remembered_whole():
    game = new_game()
    game.run("""
        outerSpec = newSpec("Outer", {onUpdate = 1/64})
        innerSpec = newSpec("Inner", {onInner = 1/32})
        innerObj = newVehicle("inner", {onInner = {innerSpec}})
        outerObj = newVehicle("outer", {onUpdate = {outerSpec}}); outerObj.inner = innerObj
        SpecializationUtil.raiseEvent(outerObj, "onUpdate")
    """)
    check(game.ev("ServerLagWatch.worst.name") == "Outer:onUpdate (outer)" and game.ev("ServerLagWatch.worst.ms") == 46.875,
          "TIME-050 a slow call counts as a whole, inner calls included")


@test
def big_memory_calls_are_logged():
    game = new_game(setup="MEM_KB = 5000")
    game.run('s = newSpec("S", {onUpdate = 1/64}); a = newVehicle("a", {onUpdate = {s}}); a.alloc = 99999')
    game.run('SpecializationUtil.raiseEvent(a, "onUpdate")')
    check(game.logged("of Lua memory in one call") is None, "TIME-051 99,999 KB is not logged")
    check(game.ev("ServerLagWatch.worst == nil"), "TIME-051 nor remembered when the call was quick")
    game.run('a.alloc = 100000; SpecializationUtil.raiseEvent(a, "onUpdate")')
    check(game.logged("[ServerLagWatch] S:onUpdate (a) added 97 MB of Lua memory in one call (15 ms)") is not None,
          f"TIME-051 100,000 KB in one call is logged: {game.logs()}")
    game.set_language("de")
    game.run("u = newUpdater(1/64, {alloc = 204800}); ServerLagWatch.wrapUpdate(u, 'u'); u:update()")
    base = translations("de")["slw_baseGame"]
    check(game.logged(f"[ServerLagWatch] {base}?: u:update added 200 MB of Lua memory in one call (15 ms)") is not None,
          f"TIME-051 timed updates too, the name in the server's language: {game.logs()}")
    game.run("MEM_KB = nil; u.alloc = 900000; clearLogs(); u:update()")
    check(game.logged("of Lua memory") is None, "TIME-051 no readout, no memory line")


@test
def slow_call_is_forgotten_after_a_freeze():
    game = new_game()
    game.run('s = newSpec("S", {onUpdate = 1/8}); a = newVehicle("a", {onUpdate = {s}})')
    game.update()
    game.run('SpecializationUtil.raiseEvent(a, "onUpdate")')
    game.update()
    check(game.freeze_line() is None, "a 125 ms call alone is no freeze")
    game.update(300)
    check(game.freeze()[1] == "S:onUpdate (a), 125 ms", f"the remembered call is named: {game.freeze_line()}")
    game.update(300)
    check(game.freeze()[1] == "unknown", f"TIME-052 after the freeze it is forgotten: {game.freeze_line()}")


@test
def a_slow_call_while_the_map_loads_is_no_culprit():
    game = new_game()
    game.run('s = newSpec("S", {onLoad = 1/8}); a = newVehicle("a", {onLoad = {s}})')
    game.run('SpecializationUtil.raiseEvent(a, "onLoad")')  # a vehicle loading before the first update
    check(game.ev("ServerLagWatch.worst ~= nil"), "the 125 ms call is remembered")
    game.update()
    game.update(300)
    check(game.freeze()[1] == "unknown",
          f"TIME-053 the first update forgets a slow call made while the map loaded: {game.freeze_line()}")
    game.run('SpecializationUtil.raiseEvent(a, "onLoad")')  # a slow call at the end of this map
    game.run("ServerLagWatch:deleteMap(); ServerLagWatch:loadMap('map')")
    game.update()
    game.update(300)
    check(game.freeze()[1] == "unknown",
          f"TIME-053 nor one made before the earlier map was unloaded: {game.freeze_line()}")


def _slow_call_then_frames(remaining_offset):
    game = new_game()
    game.run('s = newSpec("S", {onUpdate = 1/8}); a = newVehicle("a", {onUpdate = {s}})')
    game.update()
    game.run('SpecializationUtil.raiseEvent(a, "onUpdate")')
    game.update()
    for _ in range(400):  # bounded: a wrong minute would never reach 60,000 ms
        if game.ev("ServerLagWatch.memoryTimer") + 200 >= 60000:
            break
        game.update(200)
    check(game.ev("ServerLagWatch.memoryTimer") + 200 >= 60000, "TIME-052 FRZ-030 the timer counts up to the minute")
    game.update(60000 - game.ev("ServerLagWatch.memoryTimer") + remaining_offset)
    check(game.freeze_line() is None, "no freeze on the way")
    game.update(300)
    return game.freeze()[1]


@test
def slow_call_is_forgotten_after_a_minute():
    culprit = _slow_call_then_frames(-1)
    check(culprit == "S:onUpdate (a), 125 ms", f"TIME-052 59,999 ms later it is still remembered: {culprit}")
    culprit = _slow_call_then_frames(0)
    check(culprit == "unknown", f"TIME-052 60,000 ms later it is forgotten: {culprit}")
