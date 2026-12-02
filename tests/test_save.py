"""Server save (docs/specs/save.md, SAVE): start, blocking saves, end, save steps and file writes, the message."""
from harness import check, deliver, new_game, test, translations


def drawn_texts(game):
    game.run("clearDrawn(); ServerLagWatch:draw()")
    return [d.text for d in game.ev("drawn").values()]


def save_messages(game):
    """What the server sent the players about saves, in order: True = saving, False = done."""
    sent = game.ev("""(function()
        local t = {}
        for _, e in ipairs(broadcasts) do if getmetatable(e).__index == ServerSaveEvent then t[#t + 1] = e.isSaving end end
        return t
    end)()""")
    return list(sent.values())


# --- start ------------------------------------------------------------------------------------------------------

@test
def save_start_runs_the_games_save():
    game = new_game()
    game.update()
    game.run("SAVE_HOOK = function() spend(1/8) end")
    result = game.ev('{g_currentMission:saveSavegame("a", nil, "c")}')
    check(game.logged("[ServerLagWatch] Server save started") is not None, "SAVE-001 the log says the save started")
    check(save_messages(game) == [True], f"SAVE-001 every player is sent 'saving': {save_messages(game)}")
    check(game.ev("ServerLagWatch.saveShownAt == nil"), "SAVE-001 a dedicated server shows no message itself")
    check(game.ev("#savesRun == 1 and savesRun[1].n == 3 and savesRun[1].args[1] == 'a' and savesRun[1].args[3] == 'c'"),
          "SAVE-002 the game's save runs with the same arguments")
    check(game.ev("savesRun[1].mission == g_currentMission"), "SAVE-002 on the same mission")
    check(result[1] == "saved" and result[2] == 3, "SAVE-002 its results are returned")
    check(game.logged("[ServerLagWatch] saveSavegame call took 125 ms") is not None, f"SAVE-002 the call's time: {game.logs()}")
    check(game.logged("[ServerLagWatch] Save breakdown: system saves 0 ms, file writes 0 ms in 0 calls, everything else 125 ms") is not None
          and game.logged("Lua memory +") is None, f"SAVE-002 the breakdown, no memory part without a readout: {game.logs()}")
    game.run("SAVE_HOOK = nil; g_currentMission:saveSavegame()")
    check(game.count("Server save started") == 1 and save_messages(game) == [True],
          "SAVE-001 a call while the save runs starts no second save")
    check(game.ev("#savesRun") == 2, "SAVE-001 the game's save still runs")


@test
def self_hosted_host_sees_the_save():
    game = new_game(dedicated=False)
    game.run("g_currentMission:saveSavegame()")
    check(drawn_texts(game) == ["SERVER SAVE", "SERVER SAVE"], f"SAVE-001 the host's message goes up: {drawn_texts(game)}")
    check(save_messages(game) == [True], "SAVE-001 and the players are sent 'saving'")


@test
def save_breakdown():
    game = new_game(setup="MEM_KB = 10000")
    game.run("""
        WRITE_TIME = 1/128; STEP_TIME = 1/32
        xml = createXMLFile("vehicles", "/savegame1/vehicles.xml", "vehicles")
        STEP_HOOK = function(name) saveXMLFile(xml) end
        SAVE_HOOK = function()
            spend(1/64)
            ItemSystem.save({})
            saveXMLFile(xml)
            MEM_KB = MEM_KB + 2048
        end
        g_currentMission:saveSavegame()
    """)
    check(game.logged("[ServerLagWatch] saveSavegame call took 62 ms") is not None, f"SAVE-002 the call took 62.5 ms: {game.logs()}")
    line = game.logged("Save breakdown")
    check(line == "[ServerLagWatch] Save breakdown: system saves 39 ms, file writes 7 ms in 1 calls, everything else 15 ms, Lua memory +2 MB",
          f"SAVE-002 SAVE-030 SAVE-031 steps (their writes included), writes outside steps, the rest, memory: {line}")
    check(game.logged("[ServerLagWatch] Save step ItemSystem.save at +15 ms took 39 ms") is not None,
          f"SAVE-030 the step is logged with its start and time: {game.logs()}")
    check(game.logged("[ServerLagWatch] Save write saveXMLFile(/savegame1/vehicles.xml) at +46 ms took 7 ms") is not None
          and game.logged("[ServerLagWatch] Save write saveXMLFile(/savegame1/vehicles.xml) at +54 ms took 7 ms") is not None,
          f"SAVE-031 SAVE-032 both writes are logged, named by the XML file: {game.logs()}")


@test
def breakdown_rest_is_never_negative():
    game = new_game()
    game.run("""
        SAVE_HOOK = function() ServerLagWatch.saveState.stepMs = 500 end
        g_currentMission:saveSavegame()
    """)
    check(game.logged("everything else 0 ms") is not None, f"SAVE-002 the rest is never below 0: {game.logs()}")


@test
def the_save_names_the_freeze():
    game = new_game()
    game.update()
    game.run("SAVE_HOOK = function() spend(1/4 + 1/16) end; g_currentMission:saveSavegame()")
    game.update()
    check(game.freeze()[1] == "game save (saveSavegame), 312 ms in 1 call",
          f"SAVE-003 the save is the frame's biggest total: {game.freeze_line()}")
    check(game.freeze()[2] == 312, f"SAVE-003 and counts as watched time: {game.freeze_line()}")
    game = new_game()
    game.set_language("de")
    game.update()
    game.run("SAVE_HOOK = function() spend(1/8) end; g_currentMission:saveSavegame()")
    check(game.ev("ServerLagWatch.localize(ServerLagWatch.worst.name)") == translations("de")["slw_gameSave"] + " (saveSavegame)",
          "SAVE-003 the save is remembered as a slow call, in the server's language")
    check(game.ev("ServerLagWatch.worst.ms") == 125, "SAVE-003 with its time")


# --- blocking saves ---------------------------------------------------------------------------------------------

BLOCKING_LINE = "[ServerLagWatch] Saving froze the server in one go: next saves start 500 ms after the message"


def end_the_save(game):
    game.update(16, real=2)
    check(game.ev("ServerLagWatch.saveState == nil"), "the save ended")


@test
def a_save_of_250_ms_blocks():
    game = new_game()
    game.update()
    game.run("SAVE_HOOK = function() spend(255/1024) end; g_currentMission:saveSavegame()")
    check(game.logged("Saving froze") is None, "SAVE-010 a 249 ms save doesn't block")
    end_the_save(game)
    game.run("SAVE_HOOK = nil; g_currentMission:saveSavegame()")
    check(game.ev("#savesRun") == 2, "SAVE-010 so the next save runs at once")
    end_the_save(game)
    game.run("SAVE_HOOK = function() spend(1/4) end; g_currentMission:saveSavegame()")
    check(game.logged(BLOCKING_LINE) is not None, f"SAVE-010 a 250 ms save blocks: {game.logs()}")
    game = new_game(dedicated=False)
    game.run("SAVE_HOOK = function() spend(1/2) end; g_currentMission:saveSavegame()")
    end_the_save(game)
    game.run("g_currentMission:saveSavegame()")
    check(game.count("Saving froze") == 1, "SAVE-010 the line is logged the first time only")
    check(game.ev("#savesRun") == 2, "SAVE-011 a self-hosted game always saves at once")


@test
def blocking_saves_wait_for_the_message():
    game = new_game()
    game.update()
    game.run("SAVE_HOOK = function() spend(1/4) end; g_currentMission:saveSavegame()")
    end_the_save(game)
    game.run("SAVE_HOOK = nil")
    result = game.ev('{g_currentMission:saveSavegame("x", 2)}')
    check(save_messages(game) == [True, False, True], f"SAVE-011 'saving' is sent first: {save_messages(game)}")
    check(game.ev("#savesRun") == 1 and len(result) == 0, "SAVE-011 the game's save doesn't run yet")
    game.run('g_currentMission:saveSavegame("y")')
    check(game.ev("#savesRun") == 1 and save_messages(game) == [True, False, True],
          "SAVE-011 a call while a save waits does nothing")
    game.update(16, real=0.5 - 1 / 1024)
    check(game.ev("#savesRun") == 1, "SAVE-011 not before 500 ms")
    game.update(16, real=1 / 1024)
    check(game.ev("#savesRun == 2 and savesRun[2].n == 2 and savesRun[2].args[1] == 'x' and savesRun[2].args[2] == 2"),
          "SAVE-011 500 ms later the save runs with the original arguments")
    check(game.logged("[ServerLagWatch] Running the waiting save (message sent)") is not None, "SAVE-011 and says so")
    game.update(16, real=2)
    check(game.logged("(done)") is not None and save_messages(game)[-1] is False, "SAVE-011 SAVE-020 then it ends as usual")


@test
def a_waiting_save_keeps_the_running_one_going():
    game = new_game()
    game.update()
    game.run("SAVE_HOOK = function() spend(1/2) end; g_currentMission:saveSavegame()")
    game.update(16, real=1.75)
    game.run("SAVE_HOOK = nil; g_currentMission:saveSavegame()")
    check(game.ev("#savesRun") == 1, "a second save waits while the first one is still running")
    game.update(16, real=0.25)
    check(game.logged("Server save finished") is None,
          "SAVE-011 while a save waits, the running save doesn't end, though 2,000 ms were quiet")
    game.update(16, real=0.25)
    check(game.ev("#savesRun") == 2 and game.logged("Server save finished") is None, "SAVE-011 the waiting save runs")
    game.update(16, real=2)
    check(game.count("Server save finished") == 1 and save_messages(game) == [True, False],
          "SAVE-011 SAVE-020 then the save ends once, after both")


@test
def waiting_save_runs_when_the_game_closes():
    game = new_game()
    game.run("SAVE_HOOK = function() spend(1/2) end; g_currentMission:saveSavegame()")
    end_the_save(game)
    game.run("SAVE_HOOK = nil; g_currentMission:saveSavegame('z')")
    check(game.ev("#savesRun") == 1, "a save waits")
    game.run("FSBaseMission.delete(g_currentMission)")
    check(game.logged("[ServerLagWatch] Running the waiting save (game closing)") is not None, "SAVE-012 it runs right away")
    check(game.ev("#deletes == 1 and deletes[1].saves == 2 and deletes[1].pending == nil"),
          "SAVE-012 before the game's own delete runs")
    check(game.ev("deletes[1].saveState == nil") and game.logged("s (game closing)") is not None
          and game.logged("s (game closing)").startswith("[ServerLagWatch] Server save finished after"),
          "SAVE-012 and the save ends with the reason game closing, before the game's delete")
    check(save_messages(game)[-1] is False, "SAVE-012 the players are sent 'done'")
    game = new_game()
    game.run("g_currentMission:saveSavegame(); FSBaseMission.delete(g_currentMission)")
    check(game.ev("#deletes == 1 and deletes[1].saveState == nil") and game.logged("s (game closing)") is not None,
          "SAVE-012 a running save ends too when the game closes")


# --- end --------------------------------------------------------------------------------------------------------

@test
def save_ends_after_2_quiet_seconds():
    game = new_game(dedicated=False)
    game.update()
    game.run("SAVE_HOOK = function() spend(1/8) end; g_currentMission:saveSavegame()")
    game.update(16, real=2 - 1 / 1024)
    check(game.ev("ServerLagWatch.saveState ~= nil") and game.logged("Server save finished") is None,
          "SAVE-020 not done before 2,000 quiet ms")
    game.update(16, real=1 / 1024)
    check(game.logged("[ServerLagWatch] Server save finished after 2.1 s (done)") is not None,
          f"SAVE-020 done after 2,000 quiet ms: {game.logs()}")
    check(save_messages(game) == [True, False], "SAVE-020 every player is sent 'done'")
    check(game.ev("ServerLagWatch.saveHideRequested == true"), "SAVE-020 the host's message comes down")


@test
def steps_and_writes_after_the_call_keep_the_save_going():
    game = new_game()
    game.update()
    game.run("g_currentMission:saveSavegame()")
    game.update(16, real=1)
    game.run("ItemSystem.save({})")
    check(game.logged("[ServerLagWatch] Save step ItemSystem.save at +1000 ms took 0 ms (after saveSavegame returned)") is not None,
          f"SAVE-030 a step after the call is marked: {game.logs()}")
    game.update(16, real=1.5)
    check(game.logged("Server save finished") is None, "SAVE-020 a step resets the quiet time")
    game.run("WRITE_TIME = 0; saveXMLFile(1)")
    game.update(16, real=1.5)
    check(game.logged("Server save finished") is None, "SAVE-020 a file write resets the quiet time")
    game.update(16, real=0.5)
    check(game.logged("Server save finished after 4.5 s (done)") is not None, f"SAVE-020 then 2 quiet seconds end it: {game.logs()}")


@test
def save_time_limit():
    game = new_game()
    game.run("g_currentMission:saveSavegame()")
    for _ in range(299):
        game.update(16, real=1)
        game.run("ItemSystem.save({})")
    check(game.logged("Server save finished") is None, "SAVE-021 still saving after 299 s of steps")
    game.update(16, real=1)
    check(game.logged("[ServerLagWatch] Server save finished after 300.0 s (time limit)") is not None,
          f"SAVE-021 ended after 300,000 ms: {game.logs()[-3:]}")


@test
def failed_save_is_cleaned_up():
    game = new_game()
    game.update()
    game.run('SAVE_HOOK = function() error("boom") end; ok = pcall(g_currentMission.saveSavegame, g_currentMission)')
    check(game.ev("ok == false") and game.logged("Server save started") is not None, "the game's save stopped with an error")
    game.update()
    check(game.logged("[ServerLagWatch] Game save failed, see the error above in the log", "error") is not None,
          f"SAVE-022 the next update logs the error: {game.logs()}")
    game.update(16, real=2)
    check(game.logged("Server save finished after") is not None and save_messages(game) == [True, False],
          "SAVE-022 the message comes down as usual")
    game.run("SAVE_HOOK = nil; g_currentMission:saveSavegame()")
    check(game.count("Server save started") == 2 and game.count("saveSavegame call took") == 1,
          "SAVE-022 later saves are watched again")
    game.update()
    check(game.count("Game save failed") == 1, "SAVE-022 a save that returned is no failure")


@test
def unwatched_and_nested_saves_only_run_the_game():
    game = new_game()
    game.run("""
        nested = false
        SAVE_HOOK = function() if not nested then nested = true; innerResult = {g_currentMission:saveSavegame("inner")} end end
        g_currentMission:saveSavegame("outer")
    """)
    check(game.ev("#savesRun") == 2 and game.count("Server save started") == 1 and game.count("saveSavegame call took") == 1,
          "SAVE-023 a saveSavegame from inside the game's save only runs the game's save")
    check(game.ev("innerResult[1] == 'saved' and innerResult[2] == 1"), "SAVE-023 and returns its results")
    game = new_game()
    game.run("ServerLagWatch:deleteMap(); clearLogs(); WRITE_TIME = 1/32; STEP_TIME = 1/32")
    result = game.ev("{g_currentMission:saveSavegame(1, 2)}")
    check(result[1] == "saved" and result[2] == 2 and game.ev("#savesRun") == 1, "SAVE-023 PKG-013 the game's save runs")
    game.run("ItemSystem.save({}); saveXMLFile(1)")
    check(game.logs() == [] and game.ev("#broadcasts") == 0,
          f"SAVE-023 PKG-013 after the map is unloaded nothing is logged or sent: {game.logs()}")


@test
def a_players_game_hooks_no_save():
    game = new_game(server=False, setup="origSave = FSBaseMission.saveSavegame; origStep = ItemSystem.save; origWrite = saveXMLFile; origDelete = FSBaseMission.delete")
    check(game.ev("FSBaseMission.saveSavegame == origSave and ItemSystem.save == origStep and saveXMLFile == origWrite and FSBaseMission.delete == origDelete"),
          "SAVE-023 PKG-011 a player's game hooks no save function")


# --- save steps and file writes ---------------------------------------------------------------------------------

@test
def every_save_step_is_timed():
    game = new_game()
    game.run("STEP_TIME = 1/64; g_currentMission:saveSavegame()")
    for name in ["ItemSystem", "VehicleSystem", "PlaceableSystem", "HandToolSystem", "AISystem"]:
        result = game.ev(f"{{{name}.save({{}}, 1, 2)}}")
        check(result[1] == f"{name} saved" and result[2] == 2, f"SAVE-030 {name}.save returns the game's results")
        check(game.logged(f"[ServerLagWatch] Save step {name}.save at +") is not None, f"SAVE-030 {name}.save is timed and logged")
    check(game.ev("stepsRun[5].n == 2"), "SAVE-030 the step runs with the same arguments")
    game.update(16, real=2)
    game.run("clearLogs(); r = {VehicleSystem.save({})}")
    check(game.logs() == [] and game.ev("r[1] == 'VehicleSystem saved' and #stepsRun == 6"),
          "SAVE-030 outside a save a step runs unchanged, without a log line")


@test
def file_writes_are_timed():
    game = new_game(setup="expectedWriters = 0; for k, v in pairs(_G) do if type(v) == 'function' and string.sub(k, 1, 4) == 'save' then expectedWriters = expectedWriters + 1 end end")
    count = int(game.ev("expectedWriters"))
    check(count == 3, f"the stubs have three save* functions: {count}")
    check(game.logged(f"[ServerLagWatch] Timing {count} save* file functions during saves") is not None,
          f"SAVE-031 every global save* function is hooked: {game.logs()}")
    game.run("g_currentMission:saveSavegame(); WRITE_TIME = 5/1024")
    result = game.ev("{saveXMLFile(1)}")
    check(result[1] is True and result[2] == "xml", "SAVE-031 the game's results are returned")
    check(game.logged("Save write") is None, "SAVE-031 a 4.9 ms write is not logged")
    game.run("WRITE_TIME = 6/1024; saveSomething('x')")
    check(game.logged("[ServerLagWatch] Save write saveSomething at +") is not None, f"SAVE-031 a 5.9 ms write is logged: {game.logs()}")
    check(game.ev("writes[2][1] == 'saveSomething' and writes[2][2] == 'x'"), "SAVE-031 with the same arguments")
    game.update(16, real=2)
    game.run("clearLogs(); WRITE_TIME = 1/8; r = {saveXMLFile(1)}")
    check(game.logs() == [] and game.ev("r[1] == true and #writes == 3"), "SAVE-031 outside a save a write runs unchanged")


@test
def file_write_names():
    game = new_game()
    game.run("""
        WRITE_TIME = 1/64
        created = createXMLFile("v", "/savegame1/vehicles.xml", "vehicles")
        loaded = loadXMLFile("f", "/savegame1/farms.xml")
        failed = loadXMLFile("m", "missing.xml")
        g_currentMission:saveSavegame()
        saveXMLFile(created); saveXMLFile(loaded); saveXMLFile(failed)
        saveBitVectorMapToFile(55, "/savegame1/density.gdm")
        saveBitVectorMapToFile(56, "density.gdm")
        saveSomething({filename = "maps/x.grle"})
        saveSomething("hello")
        saveSomething({name = "no file"})
    """)
    check(game.ev("created == nextXmlId - 1 and loaded == nextXmlId and failed == 0"),
          "SAVE-032 createXMLFile and loadXMLFile return the game's ids")
    names = [line.split("Save write ")[1].split(" at +")[0] for line in game.logs() if "Save write " in line]
    expected = ["saveXMLFile(/savegame1/vehicles.xml)", "saveXMLFile(/savegame1/farms.xml)", "saveXMLFile",
                "saveBitVectorMapToFile(/savegame1/density.gdm)", "saveBitVectorMapToFile(density.gdm)",
                "saveSomething(maps/x.grle)", "saveSomething", "saveSomething"]
    check(names == expected, f"SAVE-032 writes are named by XML id, path, extension or filename field: {names}")


@test
def save_hooks_once_per_session():
    game = new_game()
    game.run("hooked = FSBaseMission.saveSavegame; hookedWrite = saveXMLFile; ServerLagWatch:deleteMap(); ServerLagWatch:loadMap('map')")
    check(game.ev("FSBaseMission.saveSavegame == hooked and saveXMLFile == hookedWrite"),
          "SAVE-033 a second map load doesn't hook the save again")
    check(game.count("Timing 3 save* file functions") == 1, "SAVE-033 the file writers are hooked once")
    game.run("g_currentMission:saveSavegame()")
    check(game.count("Server save started") == 1 and game.ev("#savesRun") == 1, "SAVE-033 and the save is watched once")


@test
def no_save_function_no_save_message():
    game = new_game(setup="FSBaseMission.saveSavegame = nil; origWrite = saveXMLFile")
    check(game.logged("[ServerLagWatch] FSBaseMission.saveSavegame not found, no server save message", "warning") is not None,
          f"SAVE-033 the log warns: {game.logs()}")
    check(game.logged("[ServerLagWatch] Watching 0 mod update scripts") is not None and game.ev("ServerLagWatch.installed"),
          "SAVE-033 the rest of the mod still loads")
    check(game.ev("saveXMLFile == origWrite"), "SAVE-033 and nothing else of the save is hooked")


# --- on the player's screen -------------------------------------------------------------------------------------

@test
def player_save_message_shows_at_least_2_seconds():
    server = new_game()
    player = new_game(server=False)
    deliver(server, player, "ServerSaveEvent.new(false)", "ServerSaveEvent")
    check(drawn_texts(player) == [], "SAVE-040 a 'done' without letters up does nothing")
    deliver(server, player, "ServerSaveEvent.new(true)", "ServerSaveEvent")
    check(drawn_texts(player) == ["SERVER SAVE", "SERVER SAVE"], "SAVE-040 'saving' puts the letters up")
    player.update(1000)
    deliver(server, player, "ServerSaveEvent.new(false)", "ServerSaveEvent")
    player.update(999)
    check(drawn_texts(player) != [], "SAVE-040 'done' doesn't take them down before 2,000 ms")
    player.update(1)
    check(drawn_texts(player) == [], "SAVE-040 at 2,000 ms they come down")
    deliver(server, player, "ServerSaveEvent.new(true)", "ServerSaveEvent")
    player.update(2500)
    deliver(server, player, "ServerSaveEvent.new(false)", "ServerSaveEvent")
    player.update(16)
    check(drawn_texts(player) == [], "SAVE-040 after 2,000 ms 'done' takes them down at the next update")


@test
def player_save_message_times_out():
    server = new_game()
    player = new_game(server=False)
    deliver(server, player, "ServerSaveEvent.new(true)", "ServerSaveEvent")
    for _ in range(599):
        player.update(1000)
    player.update(999)
    check(drawn_texts(player) != [], "SAVE-041 still up after 599,999 ms")
    player.update(1)
    check(drawn_texts(player) == [], "SAVE-041 down after 600,000 ms without 'done'")
