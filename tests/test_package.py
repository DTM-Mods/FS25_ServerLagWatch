"""Mod package (docs/specs/package.md, PKG): modDesc, shipped files, numbers in the docs, loading and unloading."""
import json
import xml.etree.ElementTree as ET

from harness import LANGUAGES, ROOT, SCRIPTS, check, deliver, new_game, test, translations

MODDESC = ET.parse(ROOT / "modDesc.xml").getroot()


@test
def moddesc_basics():
    check(MODDESC.get("descVersion") == "116", "PKG-001 descVersion 116")
    check(MODDESC.findtext("author") == "DTM Mods, PropaineX", "PKG-001 the author")
    check(MODDESC.findtext("title/en") == "Server Lag Watch", "PKG-001 the English title")
    check(MODDESC.findtext("iconFilename") == "icon_serverLagWatch.dds", "PKG-001 the icon")
    check(MODDESC.find("multiplayer").get("supported") == "true", "PKG-001 multiplayer is supported")
    check(MODDESC.find("l10n").get("filenamePrefix") == "translations/translation", "PKG-001 the texts come from translations/")
    files = [f.get("filename") for f in MODDESC.find("extraSourceFiles")]
    check(files == ["scripts/ServerLagWatch.lua"] == SCRIPTS, f"PKG-001 the one script: {files}")


@test
def description_in_27_languages():
    langs = [c.tag for c in MODDESC.find("description")]
    check(sorted(langs) == sorted(LANGUAGES) and len(langs) == 27, f"PKG-002 the description in the 27 languages: {langs}")
    check(all((c.text or "").strip() for c in MODDESC.find("description")), "PKG-002 none of them empty")


@test
def every_loaded_file_ships():
    paths = SCRIPTS + [MODDESC.findtext("iconFilename")]
    paths += [f"{MODDESC.find('l10n').get('filenamePrefix')}_{lang}.xml" for lang in LANGUAGES]
    for rel in paths:
        check((ROOT / rel).is_file(), f"PKG-003 {rel} ships with the mod")


@test
def numbers_in_the_docs_are_the_scripts():
    game = new_game(load_map=False)
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    en = MODDESC.findtext("description/en")
    captions = json.loads((ROOT / "screenshots" / "captions.json").read_text(encoding="utf-8"))
    freeze_ms = game.ev("ServerLagWatch.FREEZE_MS")
    check(freeze_ms == 250, "PKG-004 the freeze limit is 250 ms")
    check("longer than a quarter of a second" in readme and "longer than a quarter of a second" in en
          and "over a quarter of a second" in en, "PKG-004 README and description: a quarter of a second")
    check(f"over {freeze_ms / 1000:.2f} s" in captions["2.jpg"]["text"], "PKG-004 the screenshot caption: over 0.25 s")
    timeout_ms = game.ev("ServerLagWatch.HEARTBEAT_TIMEOUT_MS")
    check(timeout_ms == 3000 and f"stops answering for {timeout_ms // 1000} seconds" in readme
          and f"stops answering for {timeout_ms // 1000} seconds" in en, "PKG-004 the 3 seconds without an answer")
    check(len(LANGUAGES) == 27 and "all 27 game languages" in en, "PKG-004 the 27 languages")
    example = translations("en")["slw_msInCalls"].replace("%s", "300", 1).replace("%s", "20", 1)
    check(example == "300 ms in 20 calls" and f'"{example}"' in readme and f'"{example}"' in en,
          "PKG-004 the example 300 ms in 20 calls is what the English text gives")
    check('"SERVER SAVE"' in readme and translations("en")["slw_serverSave"] == "SERVER SAVE"
          and '"SERVER LAG WATCH"' in readme and game.ev("ServerLagWatch.LAG_TEXT") == "SERVER LAG WATCH",
          "PKG-004 the two messages are the ones the README names")


@test
def loading_registers_listener_and_events():
    game = new_game(load_map=False)
    check(game.ev("#listeners == 1 and listeners[1] == ServerLagWatch"), "PKG-010 the mod's event listener is registered")
    for name in ("ServerLagEvent", "ServerSaveEvent", "ServerHeartbeatEvent"):
        check(game.ev(f"eventClasses.{name} == {name}"), f"PKG-010 {name} is a network event")


@test
def a_players_game_hooks_nothing():
    game = new_game(server=False, setup="""
        origRaise = SpecializationUtil.raiseEvent
        up = newUpdater(1/32); origUp = up.update
        g_currentMission.updateables = {up}
        g_currentMission.environment = newUpdater(1/32); origEnv = g_currentMission.environment.update
        origAdd = g_currentMission.addUpdateable
    """)
    check(game.ev("SpecializationUtil.raiseEvent == origRaise"), "PKG-011 raiseEvent stays the game's own")
    check(game.ev("up.update == origUp and g_currentMission.environment.update == origEnv and g_currentMission.addUpdateable == origAdd"),
          "PKG-011 no updateable or system is timed")
    check(game.ev("ServerLagWatch.installed == false") and game.logs() == [], "PKG-011 nothing is installed or logged")
    for _ in range(5):
        game.update(16, real=2)
    check(game.freeze_line() is None and game.ev("#broadcasts") == 0, "PKG-011 no heartbeat, no freeze lines")


@test
def server_load_map_log():
    game = new_game(setup="MEM_KB = 204800; origRaise = SpecializationUtil.raiseEvent; origSave = FSBaseMission.saveSavegame")
    check(game.logged("[ServerLagWatch] Watching 0 mod update scripts, 0 updateables/managers and all vehicle/placeable scripts. "
                      "Freeze threshold 250 ms. Lua memory readout available (200 MB now).") is not None,
          f"PKG-012 the load line with the memory now: {game.logs()}")
    check(game.ev("SpecializationUtil.raiseEvent ~= origRaise and FSBaseMission.saveSavegame ~= origSave and ServerLagWatch.installed"),
          "PKG-012 the timers and hooks are on")
    game = new_game()
    check(game.logged("[ServerLagWatch] Watching 0 mod update scripts, 0 updateables/managers and all vehicle/placeable scripts. "
                      "Freeze threshold 250 ms. Lua memory readout not available.") is not None,
          f"PKG-012 not available without a readout: {game.logs()}")


@test
def unloading_stops_watching():
    game = new_game()
    game.update()
    game.run("ServerLagWatch:deleteMap()")
    game.update(500)
    check(game.freeze_line() is None, "PKG-013 no more freeze lines")
    game = new_game()
    game.run("g_currentMission:saveSavegame(); ServerLagWatch:deleteMap()")
    check(game.ev("ServerLagWatch.saveState == nil"), "PKG-013 a running save is forgotten")
    game.run("ServerLagWatch:loadMap('map')")
    game.update(16, real=5)
    check(game.logged("Server save finished") is None, "PKG-013 and never reported as finished")
    game = new_game()
    game.run("SAVE_HOOK = function() spend(1/2) end; g_currentMission:saveSavegame()")
    game.update(16, real=2)
    game.run("g_currentMission:saveSavegame(); ServerLagWatch:deleteMap(); FSBaseMission.delete(g_currentMission)")
    check(game.ev("#savesRun") == 1 and game.logged("Running the waiting save") is None, "PKG-013 a waiting save is forgotten")
    game.run("ServerLagWatch:loadMap('map')")
    game.update(16, real=1)
    check(game.ev("#savesRun") == 1, "PKG-013 and doesn't run when the next map is loaded")
    game = new_game(setup="MEM_KB = 1000")
    game.run('s = newSpec("S", {onUpdate = 1/64}); a = newVehicle("a", {onUpdate = {s}}); a.alloc = 102400')
    game.run('ServerLagWatch:deleteMap(); clearLogs(); SpecializationUtil.raiseEvent(a, "onUpdate")')
    check(game.logged("[ServerLagWatch] S:onUpdate (a) added 100 MB of Lua memory in one call (15 ms)") is not None
          and game.ev("#specCalls") == 1,
          f"PKG-013 TIME-051 the timers stay in place: a big allocation is still logged: {game.logs()}")
    server = new_game()
    player = new_game(server=False)
    deliver(server, player, "ServerHeartbeatEvent.new()", "ServerHeartbeatEvent")
    player.update(16, real=3)
    deliver(server, player, "ServerSaveEvent.new(true)", "ServerSaveEvent")
    player.run("ServerLagWatch:deleteMap(); clearDrawn(); ServerLagWatch:draw()")
    check(player.ev("#drawn") == 0, "PKG-013 both screen messages are gone")
    check(player.ev("ServerLagWatch.lagSilentSince == nil and ServerLagWatch.lagAnsweredAfter == nil"),
          "PKG-013 LAG-006 and so is the silence the lag message measured")
    player.update(16, real=10)
    player.run("clearDrawn(); ServerLagWatch:draw()")
    check(player.ev("#drawn") == 0, "PKG-013 the last heartbeat is forgotten, so no lag message follows")
