--- Server Lag Watch
--
-- Finds which mod freezes a dedicated server and tells every player when it happens.
--
-- How it works:
--  * Every vehicle/placeable script call (SpecializationUtil.raiseEvent), every mod's update(),
--    every mission updateable and the game's systems/managers are timed, and the time is added up
--    per script for the whole frame (see "Frame totals"). A freeze line names the biggest total and
--    splits the freeze into watched script time and time outside (engine / untimed code). Lua runs its garbage cleanup inside whichever script is allocating at that moment,
--    so the script that builds a huge amount of data is also the one that "pays" for the freeze.
--  * When a whole server frame takes longer than FREEZE_MS, the server writes a line to its log
--    and sends a notification to every connected player, naming the slowest script of that moment.
--  * If the game allows collectgarbage, the Lua memory each slow call added is reported too, and
--    the server logs its Lua memory once a minute.
--  * Every time the server saves the game, every player sees big red "SERVER SAVE" letters in the
--    middle of the screen until the save is done (see "Server save message" below).
--  * The server sends every player a small heartbeat each second. When a player's game hears nothing
--    for HEARTBEAT_TIMEOUT_MS, big red "SERVER LAG WATCH" letters show until the server answers again.

ServerLagWatch = {}
ServerLagWatch.modName = g_currentModName

ServerLagWatch.FREEZE_MS = 250          -- a server frame longer than this counts as a freeze (exactly 250 ms is none)
ServerLagWatch.SLOW_CALL_MS = 40        -- single script calls this slow or slower are remembered
ServerLagWatch.BIG_ALLOC_KB = 100000    -- single script calls adding this much (~100 MB) or more are logged
ServerLagWatch.NOTIFY_COOLDOWN_MS = 10000
ServerLagWatch.MEMORY_LOG_MS = 60000

ServerLagWatch.SAVE_TEXT_SIZE = 0.1         -- share of the screen height; capitals ~1 inch tall on a 27" 1440p screen
ServerLagWatch.SAVE_QUIET_MS = 2000         -- a save is done once no save step ran for this long
ServerLagWatch.SAVE_MAX_MS = 300000         -- the server ends the message after this, whatever happens
ServerLagWatch.SAVE_BLOCKING_MS = 250       -- a save call that takes this long or longer froze the server
ServerLagWatch.SAVE_DELAY_MS = 500          -- blocking saves start this much later so the message reaches players first
ServerLagWatch.SAVE_MIN_SHOW_MS = 2000      -- players see the message at least this long
ServerLagWatch.SAVE_SCREEN_TIMEOUT_MS = 600000 -- players drop the message if the "done" never arrives
ServerLagWatch.SAVE_STEP_CLASSES = {"ItemSystem", "VehicleSystem", "PlaceableSystem", "HandToolSystem", "AISystem"}
ServerLagWatch.SAVE_FILE_LOG_MS = 5         -- file writes during a save slower than this are logged by name

ServerLagWatch.LAG_TEXT = "SERVER LAG WATCH"     -- the mod's name, the same in every language
ServerLagWatch.HEARTBEAT_MS = 1000          -- server sends a heartbeat this often
ServerLagWatch.HEARTBEAT_TIMEOUT_MS = 3000  -- players show the lag message after this long without one

local gc = collectgarbage
local clock = getTimeSec

ServerLagWatch.worst = nil              -- slowest call since the last report {name, ms, kb}
ServerLagWatch.lastNotify = -math.huge
ServerLagWatch.memoryTimer = 0
ServerLagWatch.installed = false

ServerLagWatch.saveState = nil          -- server: the save running now {startedAt, lastStepAt, returned}
ServerLagWatch.pendingSave = nil        -- server: a save waiting for SAVE_DELAY_MS {mission, args, n, runAt}
ServerLagWatch.inSave = false           -- server: inside the game's own saveSavegame
ServerLagWatch.saveBlocks = false       -- server: true once a save was seen freezing the server in one go
ServerLagWatch.saveShownAt = nil        -- player: when the message went up (nil = not shown)
ServerLagWatch.saveHideRequested = false
ServerLagWatch.xmlNames = {}            -- server: xml file id -> file name, so save writes can be named
ServerLagWatch.lastUpdateClock = nil    -- server: real time of the last update (dt is capped by the game)
ServerLagWatch.lastHeartbeatSent = 0    -- server
ServerLagWatch.lastHeartbeat = nil      -- player: real time the last heartbeat arrived (nil = none yet)
ServerLagWatch.lagShownAt = nil         -- player: real time the lag message went up (nil = not shown)
ServerLagWatch.lagSilentSince = nil     -- player: arrival time of the last heartbeat before the silence
ServerLagWatch.lagAnsweredAfter = nil   -- player: seconds from that heartbeat to the first one after the silence

---------------------------------------------------------------------------------------------
-- Texts
--
-- What players see is in translations/translation_XX.xml (all 27 game languages). A freeze line is
-- built on the server, but each player reads it in their own language: the server writes the
-- translatable parts as tokens ({slw_field|14}) and localize() turns them into text on the machine
-- that shows or logs the line. Script and class names stay as they are.
---------------------------------------------------------------------------------------------

-- key -> English text, used when a translation is missing (the same texts as translation_en.xml)
ServerLagWatch.TEXTS = {
    slw_serverSave = "SERVER SAVE",
    slw_serverFroze = "Server froze %s s - %s",
    slw_unknown = "unknown",
    slw_farm = "Farm %s",
    slw_aiHelper = "AI helper",
    slw_noDriver = "no driver",
    slw_field = "Field %s",
    slw_farmland = "farmland %s",
    slw_offField = "off-field",
    slw_baseGame = "base game",
    slw_mod = "mod %s",
    slw_vehiclePlaceable = "vehicle/placeable",
    slw_slowestOne = "slowest one",
    slw_gameSave = "game save",
    slw_msInCalls = "%s ms in %s calls",
    slw_msInOneCall = "%s ms in 1 call",
}

--- The text for key in this game's language.
function ServerLagWatch.text(key)
    if g_i18n ~= nil and g_i18n:hasText(key, ServerLagWatch.modName) then
        return g_i18n:getText(key, ServerLagWatch.modName)
    end
    return ServerLagWatch.TEXTS[key] or key
end

--- A token for a translatable part of a line: tok("slw_field", 14) -> "{slw_field|14}".
local function tok(key, ...)
    local token = "{" .. key
    for i = 1, select("#", ...) do
        token = token .. "|" .. tostring((select(i, ...)))
    end
    return token .. "}"
end

--- Turns the tokens in a line into text in this game's language.
function ServerLagWatch.localize(line)
    return (tostring(line):gsub("{(slw_%a+)([^{}]*)}", function(key, rest)
        if ServerLagWatch.TEXTS[key] == nil then
            return nil -- not one of ours, keep it as it is
        end
        local args = {}
        for arg in rest:gmatch("|([^|]*)") do
            table.insert(args, arg)
        end
        local text = ServerLagWatch.text(key)
        if #args > 0 then
            text = string.format(text, unpack(args))
        end
        return text
    end))
end

ServerLagWatch.SAVE_LABEL = tok("slw_gameSave") .. " (saveSavegame)"   -- names the save in a freeze line

local function luaMemoryKb()
    if type(gc) == "function" then
        local kb = gc("count")
        if type(kb) == "number" then
            return kb
        end
    end
    return nil
end

--- Remembers a slow or memory-hungry script call.
function ServerLagWatch.record(name, ms, kb)
    if kb ~= nil and kb >= ServerLagWatch.BIG_ALLOC_KB then
        Logging.info("[ServerLagWatch] %s added %d MB of Lua memory in one call (%d ms)", ServerLagWatch.localize(name), math.floor(kb / 1024), math.floor(ms))
    end

    if ms >= ServerLagWatch.SLOW_CALL_MS then
        local worst = ServerLagWatch.worst
        if worst == nil or ms > worst.ms then
            ServerLagWatch.worst = {name = name, ms = ms, kb = kb}
        end
    end
end

---------------------------------------------------------------------------------------------
-- Frame totals
--
-- Every timed call adds its own time (minus the timed calls inside it) to an entry for its
-- script. Entries are made once per script and reused: a normal frame builds no strings and no
-- tables. ServerLagWatch:update starts a new frame by bumping frameId; an entry with an old
-- frameId counts as zero. On a freeze the entry with the biggest total of that frame is named.
---------------------------------------------------------------------------------------------

ServerLagWatch.frameId = 1
ServerLagWatch.frameWatchedMs = 0       -- time spent in watched scripts this frame (top-level calls only)
ServerLagWatch.touched = {}             -- entries used this frame (reused array)
ServerLagWatch.touchedCount = 0
ServerLagWatch.depth = 0                -- timed calls nested right now
ServerLagWatch.childMs = {}             -- per depth: time of the timed calls inside it
ServerLagWatch.namedEntries = {}        -- label -> entry (rare calls named by string, like the save)

--- A frame-total entry. label is a string, or nil when describe(entry) builds it at report time.
local function newEntry(label)
    return {label = label, ms = 0, n = 0, frame = 0, maxMs = 0, object = nil, kind = nil, className = nil, eventName = nil}
end

--- Opens a timed call. Returns the start time.
local function enter()
    local depth = ServerLagWatch.depth + 1
    ServerLagWatch.depth = depth
    ServerLagWatch.childMs[depth] = 0
    return clock()
end

--- Closes a timed call: adds its own time to entry. Returns the whole call time in ms.
local function leave(entry, t0, object)
    local ms = (clock() - t0) * 1000
    local lsw = ServerLagWatch
    local depth = lsw.depth
    local own = ms - (lsw.childMs[depth] or 0)
    depth = depth - 1
    if depth < 0 then
        depth = 0
    end
    lsw.depth = depth
    if depth > 0 then
        lsw.childMs[depth] = (lsw.childMs[depth] or 0) + ms
    else
        lsw.frameWatchedMs = lsw.frameWatchedMs + ms
    end

    if entry.frame ~= lsw.frameId then
        entry.frame = lsw.frameId
        entry.ms = 0
        entry.n = 0
        entry.maxMs = 0
        local count = lsw.touchedCount + 1
        lsw.touchedCount = count
        lsw.touched[count] = entry
    end
    entry.ms = entry.ms + own
    entry.n = entry.n + 1
    if own > entry.maxMs then
        entry.maxMs = own
        entry.object = object
    end
    return ms
end

--- Times one function call, adds it to entry and records it if it was slow.
local function timed(entry, func, ...)
    local m0 = luaMemoryKb()
    local t0 = enter()
    func(...)
    local ms = leave(entry, t0, nil)
    local kb = nil
    if m0 ~= nil then
        local m1 = luaMemoryKb()
        if m1 ~= nil then
            kb = m1 - m0
        end
    end
    if ms >= ServerLagWatch.SLOW_CALL_MS or (kb ~= nil and kb >= ServerLagWatch.BIG_ALLOC_KB) then
        ServerLagWatch.record(entry.label, ms, kb)
    end
end

--- Adds a call that was timed elsewhere (by label; only for rare calls such as the save).
function ServerLagWatch.addNamed(label, ms)
    local entry = ServerLagWatch.namedEntries[label]
    if entry == nil then
        entry = newEntry(label)
        ServerLagWatch.namedEntries[label] = entry
    end
    local t0 = enter()
    leave(entry, t0 - ms / 1000, nil)
end

--- Who is responsible for a vehicle or placeable, and where it is: "Farm 2 / JohnDoe - Field 14".
-- Only called for slow calls, so the lookups cost nothing in normal frames.
local function describeOwner(object)
    local parts = {}

    if type(object.getOwnerFarmId) == "function" then
        local farmId = object:getOwnerFarmId()
        local farm = (g_farmManager ~= nil and farmId ~= nil) and g_farmManager:getFarmById(farmId) or nil
        if farm ~= nil and farm.name ~= nil and farm.name ~= "" then
            table.insert(parts, farm.name)
        elseif farmId ~= nil then
            table.insert(parts, tok("slw_farm", farmId))
        end
    end

    -- an implement's driver sits in the tractor it hangs on
    local root = object.rootVehicle
    if type(root) ~= "table" then
        root = object
    end
    local who = nil
    if type(root.getIsAIActive) == "function" and root:getIsAIActive() then
        who = tok("slw_aiHelper")
    end
    if type(root.getIsControlled) == "function" and root:getIsControlled() and type(root.getControllerName) == "function" then
        local name = root:getControllerName()
        if name ~= nil and name ~= "" then
            who = who ~= nil and (name .. " + " .. tok("slw_aiHelper")) or name
        end
    end
    if who == nil and root.getIsControlled ~= nil then
        who = tok("slw_noDriver")
    end
    if who ~= nil then
        if #parts > 0 then
            parts[#parts] = parts[#parts] .. " / " .. who
        else
            table.insert(parts, who)
        end
    end

    local node = object.rootNode
    if type(node) == "number" and node ~= 0 and entityExists(node) and g_farmlandManager ~= nil then
        local x, _, z = getWorldTranslation(node)
        local farmland = g_farmlandManager:getFarmlandAtWorldPosition(x, z)
        if farmland ~= nil and farmland.field ~= nil then
            table.insert(parts, tok("slw_field", farmland.field.name or farmland.id))
        elseif farmland ~= nil then
            table.insert(parts, tok("slw_farmland", farmland.id))
        else
            table.insert(parts, tok("slw_offField"))
        end
    end

    return table.concat(parts, " - ")
end

--- Times every vehicle and placeable specialization call.
function ServerLagWatch.installSpecializationHook()
    -- game classes outlive a savegame; the hook looks ServerLagWatch up by name, so once is enough
    if SpecializationUtil.slwRaiseEventHooked then
        return
    end
    SpecializationUtil.slwRaiseEventHooked = true
    local originalRaiseEvent = SpecializationUtil.raiseEvent
    local entries = setmetatable({}, {__mode = "k"})   -- spec -> eventName -> entry

    SpecializationUtil.raiseEvent = function(object, eventName, ...)
        local listeners = object.eventListeners ~= nil and object.eventListeners[eventName] or nil
        if listeners == nil then
            return originalRaiseEvent(object, eventName, ...)
        end

        for _, spec in ipairs(listeners) do
            local bySpec = entries[spec]
            if bySpec == nil then
                bySpec = {}
                entries[spec] = bySpec
            end
            local entry = bySpec[eventName]
            if entry == nil then
                entry = newEntry(nil)
                entry.kind = "spec"
                entry.className = spec.className
                entry.eventName = eventName
                bySpec[eventName] = entry
            end

            local m0 = luaMemoryKb()
            local t0 = enter()
            spec[eventName](object, ...)
            local ms = leave(entry, t0, object)
            local kb = nil
            if m0 ~= nil then
                local m1 = luaMemoryKb()
                if m1 ~= nil then
                    kb = m1 - m0
                end
            end
            if ms >= ServerLagWatch.SLOW_CALL_MS or (kb ~= nil and kb >= ServerLagWatch.BIG_ALLOC_KB) then
                ServerLagWatch.record(ServerLagWatch.describeSpecCall(spec.className, eventName, object), ms, kb)
            end
        end
    end
end

--- "Class:event (vehicle) - farm / driver - field". Only called when reporting.
function ServerLagWatch.describeSpecCall(className, eventName, object)
    local name = string.format("%s:%s", tostring(className), tostring(eventName))
    if object ~= nil then
        local owner = object.configFileNameClean or (object.getName ~= nil and object:getName()) or "?"
        name = name .. " (" .. tostring(owner) .. ")"
        local who = type(object) == "table" and describeOwner(object) or nil
        if who ~= nil and who ~= "" then
            name = name .. " - " .. who
        end
    end
    return name
end

--- Times every mod's own update() (mod event listeners found in each mod's globals). Returns how
-- many are timed, those timed at an earlier map load of this session included (never timed twice).
function ServerLagWatch.installModListenerHooks()
    local seen = {}
    local count = 0

    for modName, _ in pairs(g_modIsLoaded) do
        local env = _G[modName]
        if type(env) == "table" and modName ~= ServerLagWatch.modName then
            for key, value in pairs(env) do
                if type(value) == "table" and not seen[value] and ServerLagWatch.listenerTables[value] then
                    seen[value] = true
                    count = count + 1
                elseif type(value) == "table" and not seen[value] and not ServerLagWatch.wrappedObjects[value] then
                    local update = rawget(value, "update")
                    if type(update) == "function" and (rawget(value, "loadMap") ~= nil or rawget(value, "deleteMap") ~= nil) then
                        seen[value] = true
                        ServerLagWatch.listenerTables[value] = true
                        -- also an updateable? it keeps this timer only (wrapUpdate skips it)
                        ServerLagWatch.wrappedObjects[value] = true
                        local entry = newEntry(tok("slw_mod", modName) .. ": " .. tostring(key) .. ":update")
                        value.update = function(...)
                            timed(entry, update, ...)
                        end
                        count = count + 1
                    end
                end
            end
        end
    end

    return count
end

---------------------------------------------------------------------------------------------
-- Updateables and managers
--
-- Objects in g_currentMission's updateables (base game and mods) and the managers/systems the
-- mission updates each frame get their update() timed. The timer is put on the object itself and
-- looks the real update up on its class at every call, so later hooks on the class still run.
-- Names ("base game: Environment:update", "mod FS25_X: Foo:update") are worked out once, when
-- the object is wrapped, never in a normal frame.
---------------------------------------------------------------------------------------------

ServerLagWatch.wrappedObjects = setmetatable({}, {__mode = "k"})
ServerLagWatch.listenerTables = setmetatable({}, {__mode = "k"}) -- other mods' event listeners with a timer
ServerLagWatch.classNames = setmetatable({}, {__mode = "k"})

-- managers and systems the mission may update each frame (whatever of these exists is timed)
ServerLagWatch.MISSION_SYSTEMS = {
    "environment", "aiSystem", "vehicleSystem", "placeableSystem", "itemSystem", "handToolSystem",
    "foliageSystem", "growthSystem", "trafficSystem", "economyManager", "slotSystem", "guidedTour",
    "husbandrySystem", "playerSystem", "weedSystem", "snowSystem", "stoneSystem", "fieldGroundSystem",
    "aiMessageManager", "productionChainManager"
}
ServerLagWatch.GLOBAL_MANAGERS = {
    "g_missionManager", "g_densityMapHeightManager", "g_treePlantManager", "g_farmManager",
    "g_fieldManager", "g_farmlandManager", "g_npcManager", "g_soundManager", "g_animationManager",
    "g_effectManager", "g_achievementManager", "g_collectiblesManager", "g_currentMission"
}

--- The global name of an object's class ("Environment"), or nil. Cached per class table.
local function className(object)
    local mt = getmetatable(object)
    local class = mt ~= nil and type(mt.__index) == "table" and mt.__index or nil
    if class == nil then
        return nil
    end
    local cached = ServerLagWatch.classNames[class]
    if cached ~= nil then
        return cached or nil
    end
    local found = false
    if ClassUtil ~= nil and type(ClassUtil.getClassNameByObject) == "function" then
        local name = ClassUtil.getClassNameByObject(object)
        if type(name) == "string" and name ~= "" then
            found = name
        end
    end
    if not found then
        for name, value in pairs(_G) do
            if value == class and type(name) == "string" then
                found = name
                break
            end
        end
    end
    ServerLagWatch.classNames[class] = found
    return found or nil
end

--- "base game" or "mod FS25_X", from the file a function was written in. nil if unknown.
local function sourceOf(func)
    if type(debug) ~= "table" or type(debug.getinfo) ~= "function" then
        return nil
    end
    local info = debug.getinfo(func, "S")
    if type(info) ~= "table" or type(info.source) ~= "string" then
        return nil
    end
    local mod = info.source:match("[/\\]mods[/\\]([^/\\]+)")
    if mod ~= nil then
        return tok("slw_mod", (mod:gsub("%.zip$", "")))
    end
    if info.source:find("dataS", 1, true) ~= nil then
        return tok("slw_baseGame")
    end
    return nil
end

--- Puts a timer on object:update. fallbackName names it when its class cannot be found.
function ServerLagWatch.wrapUpdate(object, fallbackName)
    if type(object) ~= "table" or object == ServerLagWatch or ServerLagWatch.wrappedObjects[object] then
        return false
    end
    if object == g_currentMission then
        -- the mission's own update runs everything else; timing it would hide the real culprit
        return false
    end
    local original = rawget(object, "update")
    local mt = getmetatable(object)
    local class = mt ~= nil and type(mt.__index) == "table" and mt.__index or nil
    local current = original or (class ~= nil and class.update) or nil
    if type(current) ~= "function" then
        return false
    end
    ServerLagWatch.wrappedObjects[object] = true

    local name = className(object) or fallbackName or "?"
    local source = sourceOf(current) or (tok("slw_baseGame") .. "?")
    local entry = newEntry(source .. ": " .. name .. ":update")

    object.update = function(...)
        local func = original
        if func == nil then
            func = class.update
        end
        timed(entry, func, ...)
    end
    return true
end

--- Times the mission's updateables (now and every one added later) and its managers.
function ServerLagWatch.installUpdateableHooks()
    local mission = g_currentMission
    local count = 0
    if mission == nil then
        return 0
    end

    local function wrapEntry(key, value)
        local done = false
        if type(value) == "table" then
            if type(value.object) == "table" then
                done = ServerLagWatch.wrapUpdate(value.object, "updateable")
            else
                done = ServerLagWatch.wrapUpdate(value, "updateable")
            end
        end
        if not done and type(key) == "table" then
            done = ServerLagWatch.wrapUpdate(key, "updateable")
        end
        if done then
            count = count + 1
        end
    end

    if type(mission.updateables) == "table" then
        for key, value in pairs(mission.updateables) do
            wrapEntry(key, value)
        end
    end

    if type(mission.addUpdateable) == "function" then
        local originalAdd = mission.addUpdateable
        mission.addUpdateable = function(self, object, ...)
            ServerLagWatch.wrapUpdate(object, "updateable")
            return originalAdd(self, object, ...)
        end
    end

    for _, field in ipairs(ServerLagWatch.MISSION_SYSTEMS) do
        if ServerLagWatch.wrapUpdate(rawget(mission, field), "mission." .. field) then
            count = count + 1
        end
    end
    for _, global in ipairs(ServerLagWatch.GLOBAL_MANAGERS) do
        if ServerLagWatch.wrapUpdate(_G[global], global) then
            count = count + 1
        end
    end

    return count
end

---------------------------------------------------------------------------------------------
-- Server save message
--
-- The game's save code is not in the published Lua source, so it is watched from the outside:
--  * FSBaseMission.saveSavegame starting = the save starts.
--  * The save is done once saveSavegame has returned and none of the game's save steps
--    (ItemSystem/VehicleSystem/... :save) has run for SAVE_QUIET_MS. That covers both a save that
--    runs in one go and one that is spread over several frames.
--  * A save that runs in one go freezes the server, so "save started" could not reach the players
--    before it ends. Once the server has seen that happen, later saves on a dedicated server wait
--    SAVE_DELAY_MS after the message is sent. A waiting save is run at once if the game is closed.
--  * Every step is logged with its time, so the server log shows how the game really saves.
---------------------------------------------------------------------------------------------

local function pack(...)
    return {n = select("#", ...), ...}
end

function ServerLagWatch.beginSave()
    local now = clock()
    ServerLagWatch.saveState = {startedAt = now, lastStepAt = now, returned = false, stepMs = 0, fileMs = 0, fileCount = 0}
    Logging.info("[ServerLagWatch] Server save started")
    g_server:broadcastEvent(ServerSaveEvent.new(true))
    if g_dedicatedServer == nil then
        ServerLagWatch.setSaveShown(true)
    end
end

function ServerLagWatch.endSave(reason)
    local state = ServerLagWatch.saveState
    if state == nil then
        return
    end
    ServerLagWatch.saveState = nil
    Logging.info("[ServerLagWatch] Server save finished after %.1f s (%s)", clock() - state.startedAt, reason)
    if g_server ~= nil then
        g_server:broadcastEvent(ServerSaveEvent.new(false))
    end
    if g_dedicatedServer == nil then
        ServerLagWatch.setSaveShown(false)
    end
end

--- Runs the game's own save and notes how long the call blocked.
-- If the game's save raises an error, the error goes to the log as usual and updateSave cleans up
-- in the next frame (see saveCallFailed).
function ServerLagWatch.runSave(originalSave, mission, ...)
    local state = ServerLagWatch.saveState
    local m0 = luaMemoryKb()
    local t0 = clock()
    ServerLagWatch.inSave = true
    local results = pack(originalSave(mission, ...))
    ServerLagWatch.inSave = false
    local ms = (clock() - t0) * 1000
    local m1 = luaMemoryKb()

    if state ~= nil then
        state.returned = true
        state.lastStepAt = clock()
        state.callMs = ms
    end
    Logging.info("[ServerLagWatch] saveSavegame call took %d ms", math.floor(ms))
    if state ~= nil then
        Logging.info("[ServerLagWatch] Save breakdown: system saves %d ms, file writes %d ms in %d calls, everything else %d ms%s",
            math.floor(state.stepMs), math.floor(state.fileMs), state.fileCount,
            math.floor(math.max(ms - state.stepMs - state.fileMs, 0)),
            (m0 ~= nil and m1 ~= nil) and string.format(", Lua memory %+d MB", math.floor((m1 - m0) / 1024)) or "")
    end
    ServerLagWatch.record(ServerLagWatch.SAVE_LABEL, ms, nil) -- so a freeze report names the save
    ServerLagWatch.addNamed(ServerLagWatch.SAVE_LABEL, ms)
    if ms >= ServerLagWatch.SAVE_BLOCKING_MS and not ServerLagWatch.saveBlocks then
        ServerLagWatch.saveBlocks = true
        Logging.info("[ServerLagWatch] Saving froze the server in one go: next saves start %d ms after the message", ServerLagWatch.SAVE_DELAY_MS)
    end
    return unpack(results, 1, results.n)
end

--- Server: saveSavegame is a single call, so inSave still being set in a later frame means the
--- game's save stopped with an error (shown in the log above). The save counts as returned, so the
--- message comes down as usual and later saves are watched again.
function ServerLagWatch.saveCallFailed()
    ServerLagWatch.inSave = false
    Logging.error("[ServerLagWatch] Game save failed, see the error above in the log")
    local state = ServerLagWatch.saveState
    if state ~= nil and not state.returned then
        state.returned = true
        state.lastStepAt = clock()
    end
end

function ServerLagWatch.runPendingSave(reason)
    local pending = ServerLagWatch.pendingSave
    if pending == nil then
        return
    end
    ServerLagWatch.pendingSave = nil
    Logging.info("[ServerLagWatch] Running the waiting save (%s)", reason)
    ServerLagWatch.runSave(pending.originalSave, pending.mission, unpack(pending.args, 1, pending.args.n))
end

function ServerLagWatch.installSaveHooks()
    if FSBaseMission == nil or FSBaseMission.saveSavegame == nil then
        Logging.warning("[ServerLagWatch] FSBaseMission.saveSavegame not found, no server save message")
        return
    end
    -- game classes outlive a savegame; the hooks look ServerLagWatch up by name, so once is enough
    if FSBaseMission.slwSaveHooksInstalled then
        return
    end
    FSBaseMission.slwSaveHooksInstalled = true

    local originalSave = FSBaseMission.saveSavegame
    FSBaseMission.saveSavegame = function(mission, ...)
        local watch = ServerLagWatch
        if not watch.installed or watch.inSave then
            return originalSave(mission, ...)
        end
        if watch.pendingSave ~= nil then
            return -- the same save is already waiting to run
        end
        if watch.saveState == nil then
            watch.beginSave()
        end
        if watch.saveBlocks and g_dedicatedServer ~= nil then
            watch.pendingSave = {originalSave = originalSave, mission = mission, args = pack(...),
                runAt = clock() + watch.SAVE_DELAY_MS / 1000}
            return
        end
        return watch.runSave(originalSave, mission, ...)
    end

    -- a save still waiting when the game closes runs right away, before anything is torn down
    FSBaseMission.delete = Utils.prependedFunction(FSBaseMission.delete, function()
        if ServerLagWatch.installed then
            ServerLagWatch.runPendingSave("game closing")
            ServerLagWatch.endSave("game closing")
        end
    end)

    for _, className in ipairs(ServerLagWatch.SAVE_STEP_CLASSES) do
        local class = _G[className]
        if type(class) == "table" and type(class.save) == "function" then
            local originalStep = class.save
            class.save = function(...)
                local state = ServerLagWatch.installed and ServerLagWatch.saveState or nil
                if state == nil then
                    return originalStep(...)
                end
                local t0 = clock()
                state.inStep = true -- file writes inside a step count toward the step, not twice
                local results = pack(originalStep(...))
                state.inStep = false
                state.lastStepAt = clock()
                state.stepMs = state.stepMs + (state.lastStepAt - t0) * 1000
                Logging.info("[ServerLagWatch] Save step %s.save at +%d ms took %d ms%s", className,
                    math.floor((t0 - state.startedAt) * 1000), math.floor((state.lastStepAt - t0) * 1000),
                    state.returned and " (after saveSavegame returned)" or "")
                return unpack(results, 1, results.n)
            end
        end
    end

    ServerLagWatch.installFileWriteHooks()
end

--- Names a file write from its arguments: an xml id, a file name, or an object with .filename.
local function describeWrite(funcName, ...)
    for i = 1, select("#", ...) do
        local arg = select(i, ...)
        if type(arg) == "number" and ServerLagWatch.xmlNames[arg] ~= nil then
            return string.format("%s(%s)", funcName, ServerLagWatch.xmlNames[arg])
        elseif type(arg) == "string" and (arg:find("/", 1, true) or arg:find("%.%a+$")) then
            return string.format("%s(%s)", funcName, arg)
        elseif type(arg) == "table" and type(rawget(arg, "filename")) == "string" then
            return string.format("%s(%s)", funcName, arg.filename)
        end
    end
    return funcName
end

--- Times every global save* function (engine file writers such as saveXMLFile, saveBitVectorMapToFile)
--- while a save runs, and remembers xml file names so the log can say which file was slow.
function ServerLagWatch.installFileWriteHooks()
    local names = {}
    for name, value in pairs(_G) do
        if type(name) == "string" and type(value) == "function" and name:match("^save") then
            table.insert(names, name)
        end
    end

    for _, name in ipairs(names) do
        local original = _G[name]
        _G[name] = function(...)
            local state = ServerLagWatch.installed and ServerLagWatch.saveState or nil
            if state == nil then
                return original(...)
            end
            local t0 = clock()
            local results = pack(original(...))
            local t1 = clock()
            local ms = (t1 - t0) * 1000
            if not state.inStep then
                state.fileMs = state.fileMs + ms
                state.fileCount = state.fileCount + 1
            end
            state.lastStepAt = t1
            if ms >= ServerLagWatch.SAVE_FILE_LOG_MS then
                Logging.info("[ServerLagWatch] Save write %s at +%d ms took %d ms", describeWrite(name, ...),
                    math.floor((t0 - state.startedAt) * 1000), math.floor(ms))
            end
            return unpack(results, 1, results.n)
        end
    end

    for _, name in ipairs({"createXMLFile", "loadXMLFile"}) do
        local original = _G[name]
        if type(original) == "function" then
            _G[name] = function(objectName, filename, ...)
                local id = original(objectName, filename, ...)
                if type(id) == "number" and id ~= 0 and type(filename) == "string" then
                    ServerLagWatch.xmlNames[id] = filename
                end
                return id
            end
        end
    end

    Logging.info("[ServerLagWatch] Timing %d save* file functions during saves", #names)
end

--- Server, every frame: starts a waiting save and decides when the running one is done.
function ServerLagWatch.updateSave()
    if ServerLagWatch.inSave then
        ServerLagWatch.saveCallFailed()
    end
    local now = clock()
    local pending = ServerLagWatch.pendingSave
    if pending ~= nil and now >= pending.runAt then
        ServerLagWatch.runPendingSave("message sent")
    end

    local state = ServerLagWatch.saveState
    if state == nil or ServerLagWatch.pendingSave ~= nil then
        return
    end
    if (now - state.startedAt) * 1000 >= ServerLagWatch.SAVE_MAX_MS then
        ServerLagWatch.endSave("time limit")
    elseif state.returned and (now - state.lastStepAt) * 1000 >= ServerLagWatch.SAVE_QUIET_MS then
        ServerLagWatch.endSave("done")
    end
end

--- Player: puts the message up or asks for it to come down (after SAVE_MIN_SHOW_MS).
function ServerLagWatch.setSaveShown(isSaving)
    if isSaving then
        ServerLagWatch.saveShownAt = g_time or 0
        ServerLagWatch.saveHideRequested = false
    elseif ServerLagWatch.saveShownAt ~= nil then
        ServerLagWatch.saveHideRequested = true
    end
end

function ServerLagWatch.updateSaveMessage()
    local shownAt = ServerLagWatch.saveShownAt
    if shownAt == nil then
        return
    end
    local shownFor = (g_time or 0) - shownAt
    if (ServerLagWatch.saveHideRequested and shownFor >= ServerLagWatch.SAVE_MIN_SHOW_MS)
        or shownFor >= ServerLagWatch.SAVE_SCREEN_TIMEOUT_MS then
        ServerLagWatch.saveShownAt = nil
        ServerLagWatch.saveHideRequested = false
    end
end

--- Server, every frame: sends the heartbeat players use to notice a frozen server.
function ServerLagWatch.updateHeartbeat(now)
    if now - ServerLagWatch.lastHeartbeatSent >= ServerLagWatch.HEARTBEAT_MS / 1000 then
        ServerLagWatch.lastHeartbeatSent = now
        g_server:broadcastEvent(ServerHeartbeatEvent.new())
    end
end

--- Player: shows "SERVER LAG WATCH" while no heartbeat arrives, hides it once they come back.
function ServerLagWatch.updateLagMessage()
    local last = ServerLagWatch.lastHeartbeat
    if last == nil or g_server ~= nil then
        return -- no heartbeat seen yet, or this game is the server itself
    end
    local now = clock()
    local silentMs = (now - last) * 1000
    if silentMs >= ServerLagWatch.HEARTBEAT_TIMEOUT_MS then
        if ServerLagWatch.lagShownAt == nil then
            ServerLagWatch.lagShownAt = now
            Logging.info("[ServerLagWatch] No word from the server for %.1f s", silentMs / 1000)
        end
        if ServerLagWatch.lagSilentSince == nil or ServerLagWatch.lagAnsweredAfter ~= nil then
            -- a new silence (also one that starts again while the letters are still up)
            ServerLagWatch.lagSilentSince = last
            ServerLagWatch.lagAnsweredAfter = nil
        end
    elseif ServerLagWatch.lagShownAt ~= nil then
        if ServerLagWatch.lagAnsweredAfter == nil then
            -- the first heartbeat after the silence: how long the server really said nothing
            ServerLagWatch.lagAnsweredAfter = last - (ServerLagWatch.lagSilentSince or last)
        end
        if (now - ServerLagWatch.lagShownAt) * 1000 >= ServerLagWatch.SAVE_MIN_SHOW_MS then
            Logging.info("[ServerLagWatch] Server answering again after %.1f s", ServerLagWatch.lagAnsweredAfter)
            ServerLagWatch.lagShownAt = nil
            ServerLagWatch.lagSilentSince = nil
            ServerLagWatch.lagAnsweredAfter = nil
        end
    end
end

local function drawBigText(text, size)
    setTextBold(true)
    setTextAlignment(RenderText.ALIGN_CENTER)
    setTextVerticalAlignment(RenderText.VERTICAL_ALIGN_MIDDLE)
    setTextColor(0, 0, 0, 0.8)
    renderText(0.5 + size * 0.03, 0.5 - size * 0.04, size, text)
    setTextColor(1, 0, 0, 1)
    renderText(0.5, 0.5, size, text)
    setTextColor(1, 1, 1, 1)
    setTextVerticalAlignment(RenderText.VERTICAL_ALIGN_BASELINE)
    setTextAlignment(RenderText.ALIGN_LEFT)
    setTextBold(false)
end

function ServerLagWatch:draw()
    -- a save freezes the server too, so the save message wins
    if self.saveShownAt ~= nil then
        drawBigText(self.text("slw_serverSave"), self.SAVE_TEXT_SIZE)
    elseif self.lagShownAt ~= nil then
        drawBigText(self.LAG_TEXT, self.SAVE_TEXT_SIZE)
    end
end

---------------------------------------------------------------------------------------------

function ServerLagWatch:loadMap(filename)
    if g_server == nil then
        return
    end

    self:installSpecializationHook()
    local count = self:installModListenerHooks()
    local updateables = self.installUpdateableHooks()
    self.installSaveHooks()
    self.installed = true

    local kb = luaMemoryKb()
    Logging.info("[ServerLagWatch] Watching %d mod update scripts, %d updateables/managers and all vehicle/placeable scripts. Freeze threshold %d ms. Lua memory readout %s.",
        count, updateables, self.FREEZE_MS, kb ~= nil and string.format("available (%d MB now)", math.floor(kb / 1024)) or "not available")
end

function ServerLagWatch:deleteMap()
    self.installed = false
    self.inSave = false
    self.saveState = nil
    self.pendingSave = nil
    self.saveShownAt = nil
    self.lastHeartbeat = nil
    self.lagShownAt = nil
    self.lagSilentSince = nil
    self.lagAnsweredAfter = nil
    -- the next map's first update must not measure the time spent in the menus and loading as a freeze
    self.lastUpdateClock = nil
    -- the next map's first freeze is sent, whatever g_time did meanwhile
    self.lastNotify = -math.huge
end

function ServerLagWatch:update(dt)
    self.updateSaveMessage()
    self.updateLagMessage()
    if not self.installed then
        return
    end
    self.updateSave()

    -- the game caps dt, so a long freeze only shows in real time
    local now = clock()
    if self.lastUpdateClock ~= nil then
        dt = math.max(dt, (now - self.lastUpdateClock) * 1000)
    else
        -- the map's first update: a slow call while loading (or from an unloaded map) is no culprit
        self.worst = nil
    end
    self.lastUpdateClock = now
    self.updateHeartbeat(now)

    if dt > self.FREEZE_MS then
        local top = self.frameCulprit()
        local worst = self.worst
        local culprit = tok("slw_unknown")
        if top ~= nil and (worst == nil or top.ms >= worst.ms) then
            culprit = top.name .. ", " .. (top.n == 1 and tok("slw_msInOneCall", math.floor(top.ms))
                or tok("slw_msInCalls", math.floor(top.ms), top.n))
        elseif worst ~= nil then
            -- a single slow call bigger than any total of this frame
            culprit = string.format("%s, %d ms", worst.name, math.floor(worst.ms))
            if worst.kb ~= nil then
                culprit = culprit .. string.format(", +%d MB", math.floor(worst.kb / 1024))
            end
        end
        local watched = math.min(self.frameWatchedMs, dt)

        Logging.info("[ServerLagWatch] SERVER FROZE for %d ms. Slowest script: %s. Watched scripts: %d ms, outside: %d ms",
            math.floor(dt), self.localize(culprit), math.floor(watched), math.floor(dt - watched))

        local now = g_time or 0
        if now - self.lastNotify >= self.NOTIFY_COOLDOWN_MS then
            self.lastNotify = now
            g_server:broadcastEvent(ServerLagEvent.new(math.floor(dt), culprit))
            if g_dedicatedServer == nil then
                -- self-hosted game: the host plays on this machine and should see it too
                ServerLagWatch.showWarning(math.floor(dt), culprit)
            end
        end

        self.worst = nil
    end

    self.memoryTimer = self.memoryTimer + dt
    if self.memoryTimer >= self.MEMORY_LOG_MS then
        self.memoryTimer = 0
        local kb = luaMemoryKb()
        if kb ~= nil then
            Logging.info("[ServerLagWatch] Lua memory %d MB", math.floor(kb / 1024))
        end
        -- slow calls that did not cause a freeze are forgotten after a minute
        self.worst = nil
    end

    self.newFrame()
end

--- Starts a new frame for the frame totals (no tables, no strings).
function ServerLagWatch.newFrame()
    local lsw = ServerLagWatch
    local touched = lsw.touched
    for i = lsw.touchedCount, 1, -1 do
        touched[i] = nil
    end
    lsw.touchedCount = 0
    lsw.frameWatchedMs = 0
    lsw.depth = 0
    lsw.frameId = lsw.frameId + 1
end

--- The script with the biggest total this frame: {name, ms, n}, or nil. Only called on a freeze.
function ServerLagWatch.frameCulprit()
    local best = nil
    for i = 1, ServerLagWatch.touchedCount do
        local entry = ServerLagWatch.touched[i]
        if best == nil or entry.ms > best.ms then
            best = entry
        end
    end
    if best == nil or best.ms < 1 then
        return nil
    end
    local name = best.label
    if name == nil and best.kind == "spec" then
        name = tok("slw_vehiclePlaceable") .. " " .. ServerLagWatch.describeSpecCall(best.className, best.eventName, best.object)
        if best.n > 1 then
            name = name .. " (" .. tok("slw_slowestOne") .. ")"
        end
    end
    return {name = name or "?", ms = best.ms, n = best.n}
end

--- Shown on every player's screen.
function ServerLagWatch.showWarning(ms, culprit)
    local seconds = string.format("%.1f", ms / 1000)
    if g_i18n ~= nil and type(g_i18n.formatNumber) == "function" then
        seconds = g_i18n:formatNumber(ms / 1000, 1) -- "1.2" or "1,2", as the player's language writes it
    end
    local text = string.format(ServerLagWatch.text("slw_serverFroze"), seconds, ServerLagWatch.localize(culprit))
    Logging.info("[ServerLagWatch] %s", text)
    if g_currentMission ~= nil and g_currentMission.addIngameNotification ~= nil then
        g_currentMission:addIngameNotification(FSBaseMission.INGAME_NOTIFICATION_CRITICAL, text)
    end
end


ServerLagEvent = {}
local ServerLagEvent_mt = Class(ServerLagEvent, Event)
InitEventClass(ServerLagEvent, "ServerLagEvent")

function ServerLagEvent.emptyNew()
    return Event.new(ServerLagEvent_mt)
end

function ServerLagEvent.new(ms, culprit)
    local self = ServerLagEvent.emptyNew()
    self.ms = ms
    self.culprit = culprit
    return self
end

function ServerLagEvent:readStream(streamId, connection)
    self.ms = streamReadInt32(streamId)
    self.culprit = streamReadString(streamId)
    self:run(connection)
end

function ServerLagEvent:writeStream(streamId, connection)
    streamWriteInt32(streamId, self.ms)
    streamWriteString(streamId, self.culprit)
end

function ServerLagEvent:run(connection)
    if connection:getIsServer() then
        ServerLagWatch.showWarning(self.ms, self.culprit)
    end
end


ServerSaveEvent = {}
local ServerSaveEvent_mt = Class(ServerSaveEvent, Event)
InitEventClass(ServerSaveEvent, "ServerSaveEvent")

function ServerSaveEvent.emptyNew()
    return Event.new(ServerSaveEvent_mt)
end

function ServerSaveEvent.new(isSaving)
    local self = ServerSaveEvent.emptyNew()
    self.isSaving = isSaving
    return self
end

function ServerSaveEvent:readStream(streamId, connection)
    self.isSaving = streamReadBool(streamId)
    self:run(connection)
end

function ServerSaveEvent:writeStream(streamId, connection)
    streamWriteBool(streamId, self.isSaving)
end

function ServerSaveEvent:run(connection)
    if connection:getIsServer() then
        ServerLagWatch.setSaveShown(self.isSaving)
    end
end


ServerHeartbeatEvent = {}
local ServerHeartbeatEvent_mt = Class(ServerHeartbeatEvent, Event)
InitEventClass(ServerHeartbeatEvent, "ServerHeartbeatEvent")

function ServerHeartbeatEvent.emptyNew()
    return Event.new(ServerHeartbeatEvent_mt)
end

function ServerHeartbeatEvent.new()
    return ServerHeartbeatEvent.emptyNew()
end

function ServerHeartbeatEvent:readStream(streamId, connection)
    self:run(connection)
end

function ServerHeartbeatEvent:writeStream(streamId, connection)
end

function ServerHeartbeatEvent:run(connection)
    if connection:getIsServer() then
        ServerLagWatch.lastHeartbeat = clock()
    end
end


addModEventListener(ServerLagWatch)
