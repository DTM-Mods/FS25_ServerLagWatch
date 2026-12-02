"""A small stand-in for Farming Simulator 25, enough to run Server Lag Watch's real script offline.

The shipped script (scripts/ServerLagWatch.lua, the only one modDesc loads) is loaded unchanged into Lua 5.1 (the
lupa package) on top of stubs for the engine globals it touches: the clock, the Lua memory readout, the log, the
mission and its save, the save steps and file writers, SpecializationUtil, the farm and farmland managers, text
drawing, the translations and network streams.

The clock is fake: getTimeSec() returns the Lua global NOW (seconds), which only moves when a test or a stub moves
it (`spend(seconds)`), so every time the mod measures is exact. Times are multiples of 1/1024 s so they stay exact
in floating point. collectgarbage("count") returns the global MEM_KB (nil = no readout).

Tests use `test` to register themselves, `check` to assert, and `new_game()` for a fresh game with the mod loaded.
"""
import pathlib
import re
import xml.etree.ElementTree as ET

try:
    import lupa.lua51 as lupa_lua  # lupa 2.x ships several Lua versions; the game runs 5.1
except ImportError:  # pragma: no cover - older lupa with one embedded Lua
    import lupa as lupa_lua

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ["scripts/ServerLagWatch.lua"]
MOD_NAME = "FS25_ServerLagWatch"
LANGUAGES = ["br", "cs", "ct", "cz", "da", "de", "ea", "en", "es", "fc", "fi", "fr", "hu", "id", "it", "jp", "kr",
             "nl", "no", "pl", "pt", "ro", "ru", "sv", "tr", "uk", "vi"]

# GIANTS Lua has `continue`, Lua 5.1 doesn't: the copy the tests load turns it into an empty `do end`, the way
# DTM-Mods/.github ci/fs25_mod.py does in its Lua check. The shipped file is never changed.
CONTINUE_RE = re.compile(r"(?<![\w.:'\"])continue(?![\w])")

TESTS = []


def test(fn):
    TESTS.append(fn)
    return fn


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def translations(lang):
    """key -> text of translations/translation_<lang>.xml."""
    root = ET.parse(ROOT / "translations" / f"translation_{lang}.xml").getroot()
    return {e.get("k"): e.get("v") for e in root.findall("elements/e")}


# ---------------------------------------------------------------------------------------------------------------
# Network streams: a shared Python list per stream id, typed, so a reader that reads in another order fails
# ---------------------------------------------------------------------------------------------------------------

STREAMS = {}


def _writer(kind, convert=lambda v: v):
    def write(sid, value):
        STREAMS.setdefault(int(sid), []).append((kind, convert(value)))
    return write


def _reader(kind):
    def read(sid):
        items = STREAMS.get(int(sid), [])
        if not items:
            raise AssertionError(f"stream {sid}: read {kind} past the end")
        item = items.pop(0)
        if item[0] != kind:
            raise AssertionError(f"stream {sid}: read {kind} but {item} was written")
        return item[1]
    return read


STREAM_FUNCS = {
    "streamWriteBool": _writer("bool", bool), "streamReadBool": _reader("bool"),
    "streamWriteInt32": _writer("int32", int), "streamReadInt32": _reader("int32"),
    "streamWriteString": _writer("string", str), "streamReadString": _reader("string"),
}


def stream(sid):
    """What was written to stream sid, as (kind, value) pairs."""
    return list(STREAMS.get(sid, []))


# ---------------------------------------------------------------------------------------------------------------
# The game, as far as the script uses it
# ---------------------------------------------------------------------------------------------------------------

GAME = r"""
-- the clock and the memory readout ------------------------------------------------------------------------------
NOW = 100
function getTimeSec() return NOW end
function spend(seconds) NOW = NOW + seconds end
MEM_KB = nil
collectgarbage = function(what) if what == "count" then return MEM_KB end return 0 end
g_time = 0

-- the log -------------------------------------------------------------------------------------------------------
logs = {}
local function log(level, fmt, ...) logs[#logs + 1] = {level = level, text = string.format(fmt, ...)} end
Logging = {
    info = function(fmt, ...) log("info", fmt, ...) end,
    warning = function(fmt, ...) log("warning", fmt, ...) end,
    error = function(fmt, ...) log("error", fmt, ...) end,
}
function logged(text, level)
    for _, l in ipairs(logs) do
        if string.find(l.text, text, 1, true) and (level == nil or l.level == level) then return l.text end
    end
    return nil
end
function countLogged(text)
    local n = 0
    for _, l in ipairs(logs) do if string.find(l.text, text, 1, true) then n = n + 1 end end
    return n
end
function lastLogged(text)
    local found = nil
    for _, l in ipairs(logs) do if string.find(l.text, text, 1, true) then found = l.text end end
    return found
end
function clearLogs() logs = {} end

-- classes, events, listeners -------------------------------------------------------------------------------------
g_currentModName = "FS25_ServerLagWatch"
function Class(members, baseClass)
    if baseClass ~= nil then setmetatable(members, {__index = baseClass}) end
    return {__index = members}
end
Event = {new = function(mt) return setmetatable({}, mt) end}
eventClasses = {}
function InitEventClass(cls, name) eventClasses[name] = cls end
listeners = {}
function addModEventListener(l) listeners[#listeners + 1] = l end

-- network --------------------------------------------------------------------------------------------------------
broadcasts = {}
SERVER = {broadcastEvent = function(self, event) broadcasts[#broadcasts + 1] = event end}
function countBroadcasts(class, field, value)
    local n = 0
    for _, e in ipairs(broadcasts) do
        if getmetatable(e).__index == class and (field == nil or e[field] == value) then n = n + 1 end
    end
    return n
end
function newConnection(isServer) return {getIsServer = function(self) return isServer end} end

-- translations and numbers ---------------------------------------------------------------------------------------
LANG = {}            -- key -> text of this game's language (filled from translations/ by the tests)
DECIMAL = "."
g_i18n = {}
-- the game keeps every mod's texts apart: only asked under this mod's name does it find them
function g_i18n:hasText(key, env) return env == "FS25_ServerLagWatch" and LANG[key] ~= nil end
function g_i18n:getText(key, env) return LANG[key] end
function g_i18n:formatNumber(v, precision)
    return (string.gsub(string.format("%." .. precision .. "f", v), "%.", DECIMAL))
end

-- the mission and its save ---------------------------------------------------------------------------------------
notifications = {}
savesRun = {}
SAVE_HOOK = nil       -- runs inside the game's saveSavegame (a test lets time pass or calls save steps here)
FSBaseMission = {INGAME_NOTIFICATION_CRITICAL = "critical"}
function FSBaseMission.saveSavegame(self, ...)
    savesRun[#savesRun + 1] = {mission = self, n = select("#", ...), args = {...}}
    if SAVE_HOOK ~= nil then SAVE_HOOK(...) end
    return "saved", select("#", ...)
end
deletes = {}
function FSBaseMission.delete(self)
    deletes[#deletes + 1] = {saves = #savesRun, saveState = ServerLagWatch.saveState,
        pending = ServerLagWatch.pendingSave, logs = #logs}
end
Utils = {prependedFunction = function(old, new) return function(...) new(...) return old(...) end end}

added = {}
function newMission()
    local mission = setmetatable({updateables = {}}, {__index = FSBaseMission})
    function mission:addIngameNotification(kind, text) notifications[#notifications + 1] = {kind = kind, text = text} end
    function mission:addUpdateable(object, extra) added[#added + 1] = {object = object, extra = extra}
        self.updateables[#self.updateables + 1] = {object = object} end
    return mission
end
g_currentMission = newMission()

-- the game's save steps and file writers -------------------------------------------------------------------------
STEP_CLASSES = {"ItemSystem", "VehicleSystem", "PlaceableSystem", "HandToolSystem", "AISystem"}
stepsRun = {}
STEP_TIME = 0         -- seconds each save step takes
for _, name in ipairs(STEP_CLASSES) do
    local cls = {}
    cls.save = function(self, ...)
        stepsRun[#stepsRun + 1] = {name = name, self = self, n = select("#", ...)}
        NOW = NOW + STEP_TIME
        if STEP_HOOK ~= nil then STEP_HOOK(name) end
        return name .. " saved", 2
    end
    _G[name] = cls
end
writes = {}
WRITE_TIME = 0        -- seconds each file write takes
function saveXMLFile(id) writes[#writes + 1] = {"saveXMLFile", id} NOW = NOW + WRITE_TIME return true, "xml" end
function saveBitVectorMapToFile(id, filename) writes[#writes + 1] = {"saveBitVectorMapToFile", filename}
    NOW = NOW + WRITE_TIME return true end
function saveSomething(arg) writes[#writes + 1] = {"saveSomething", arg} NOW = NOW + WRITE_TIME return "done" end
nextXmlId = 100
function createXMLFile(objectName, filename, rootName) nextXmlId = nextXmlId + 1 return nextXmlId end
function loadXMLFile(objectName, filename)
    if filename == "missing.xml" then return 0 end
    nextXmlId = nextXmlId + 1
    return nextXmlId
end

-- vehicles and placeables ----------------------------------------------------------------------------------------
rawEvents = {}
SpecializationUtil = {raiseEvent = function(object, eventName, ...)
    rawEvents[#rawEvents + 1] = {object = object, eventName = eventName, n = select("#", ...)}
end}
farms = {}
g_farmManager = {getFarmById = function(self, id) return farms[id] end}
FARMLAND_AT = nil     -- function(x, z) -> farmland or nil
g_farmlandManager = {getFarmlandAtWorldPosition = function(self, x, z)
    if FARMLAND_AT ~= nil then return FARMLAND_AT(x, z) end return nil end}
nodes = {}            -- node id -> {x, y, z}
function entityExists(node) return nodes[node] ~= nil end
function getWorldTranslation(node) local p = nodes[node] return p[1], p[2], p[3] end

-- a specialization whose events take `seconds` each (or the object's `cost`); an object's `alloc` adds Lua memory,
-- its `inner` raises "onInner" on another object from inside the call
specCalls = {}
function newSpec(className, events)
    local spec = {className = className}
    for eventName, seconds in pairs(events) do
        spec[eventName] = function(object, ...)
            specCalls[#specCalls + 1] = {spec = className, event = eventName, object = object,
                n = select("#", ...), arg = (...)}
            NOW = NOW + (object.cost or seconds)
            if object.alloc ~= nil and MEM_KB ~= nil then MEM_KB = MEM_KB + object.alloc end
            if object.inner ~= nil then SpecializationUtil.raiseEvent(object.inner, "onInner") end
        end
    end
    return spec
end
function newVehicle(name, eventListeners) return {configFileNameClean = name, eventListeners = eventListeners} end

-- a table with its own update() that takes `seconds`; `alloc` adds Lua memory
function newUpdater(seconds, o)
    o = o or {}
    o.calls = {}
    o.update = function(self, ...)
        o.calls[#o.calls + 1] = {self = self, n = select("#", ...), dt = (...)}
        NOW = NOW + seconds
        if o.alloc ~= nil and MEM_KB ~= nil then MEM_KB = MEM_KB + o.alloc end
    end
    return o
end

--- The frame's biggest total as text in this game's language, or nil.
function culpritName()
    local top = ServerLagWatch.frameCulprit()
    if top == nil then return nil end
    return ServerLagWatch.localize(top.name)
end

-- other mods -----------------------------------------------------------------------------------------------------
g_modIsLoaded = {FS25_ServerLagWatch = true}

-- drawing --------------------------------------------------------------------------------------------------------
RenderText = {ALIGN_LEFT = 0, ALIGN_CENTER = 1, ALIGN_RIGHT = 2, VERTICAL_ALIGN_BASELINE = 0,
    VERTICAL_ALIGN_MIDDLE = 1, VERTICAL_ALIGN_TOP = 2}
drawn = {}
textState = {bold = false, align = 0, valign = 0, color = {1, 1, 1, 1}}
function setTextBold(b) textState.bold = b end
function setTextAlignment(a) textState.align = a end
function setTextVerticalAlignment(a) textState.valign = a end
function setTextColor(r, g, b, a) textState.color = {r, g, b, a} end
function renderText(x, y, size, text)
    drawn[#drawn + 1] = {x = x, y = y, size = size, text = text, bold = textState.bold, align = textState.align,
        valign = textState.valign, r = textState.color[1], g = textState.color[2], b = textState.color[3],
        a = textState.color[4]}
end
function clearDrawn() drawn = {} end
"""


class Game:
    """One machine (the server, a self-hosted host or a player's game) with the mod loaded."""

    def __init__(self, lua):
        self.lua = lua
        self.g = lua.globals()
        self.slw = self.g.ServerLagWatch

    def run(self, code):
        return self.lua.execute(code)

    def ev(self, expr):
        return self.lua.eval(expr)

    def logged(self, text, level=None):
        return self.g.logged(text, level)

    def count(self, text):
        return self.g.countLogged(text)

    def last(self, text):
        return self.g.lastLogged(text)

    def logs(self):
        return [entry.text for entry in self.ev("logs").values()]

    def set_language(self, lang):
        """The game's language: LANG holds that translation file's texts."""
        self.run("LANG = {}")
        lang_table = self.g.LANG
        for key, value in translations(lang).items():
            lang_table[key] = value

    def update(self, dt=16, real=None):
        """One update of the mod: real seconds pass first, then ServerLagWatch:update(dt).

        By default dt/1024 s of real time pass: a bit less than dt (so dt is the frame's time) and exact in floating
        point, so later times stay exact too."""
        seconds = dt / 1024 if real is None else real
        self.run(f"spend({seconds!r}); g_time = g_time + {dt!r}; ServerLagWatch:update({dt!r})")

    def freeze_line(self):
        return self.last("SERVER FROZE for")

    def freeze(self):
        """The last freeze line split up: (D ms, culprit, watched ms, outside ms), or None."""
        line = self.freeze_line()
        if line is None:
            return None
        m = re.fullmatch(r"\[ServerLagWatch\] SERVER FROZE for (\d+) ms\. Slowest script: (.*)\. "
                         r"Watched scripts: (\d+) ms, outside: (\d+) ms", line)
        if m is None:
            raise AssertionError(f"freeze line in an unknown form: {line}")
        return int(m.group(1)), m.group(2), int(m.group(3)), int(m.group(4))

    def culprit_of(self, work, dt=300):
        """Starts a frame, runs the Lua `work`, then a freezing update; returns the freeze line's culprit."""
        self.update()
        self.run(work)
        self.update(dt)
        found = self.freeze()
        check(found is not None, f"a freeze was logged after: {work}")
        return found[1]


def deliver(sender, receiver, event_expr, class_name, from_server=True, sid=7):
    """Writes the event `event_expr` (Lua, on sender) to a stream and reads it as class_name on receiver."""
    STREAMS.pop(sid, None)
    sender.run(f"local e = {event_expr}; e:writeStream({sid}, nil)")
    written = stream(sid)
    receiver.run(f"local e = {class_name}.emptyNew(); e:readStream({sid}, newConnection({'true' if from_server else 'false'}))")
    return written


def load_script(lua, rel, root=ROOT):
    src = (root / rel).read_text(encoding="utf-8")
    src = CONTINUE_RE.sub("do end", src)
    run = lua.eval("function(src, name) local fn, err = loadstring(src, name) if fn == nil then error(err, 0) end fn() end")
    run(src, "@" + rel)


def new_game(server=True, dedicated=True, load_map=True, setup=None, lang="en"):
    """A fresh game with the mod loaded.

    server: this game is the server (g_server set); dedicated: a dedicated server (g_dedicatedServer set), else a
    self-hosted game whose host plays on it. `setup` is Lua run after the stubs and before the script loads.
    """
    STREAMS.clear()
    lua = lupa_lua.LuaRuntime(unpack_returned_tuples=True)
    g = lua.globals()
    for name, fn in STREAM_FUNCS.items():
        g[name] = fn
    lua.execute(GAME)
    if server:
        lua.execute("g_server = SERVER")
    if server and dedicated:
        lua.execute("g_dedicatedServer = {}")
    if setup:
        lua.execute(setup)
    for rel in SCRIPTS:
        load_script(lua, rel)
    game = Game(lua)
    if lang:
        game.set_language(lang)
    if load_map:
        game.run("ServerLagWatch:loadMap('map')")
    return game
