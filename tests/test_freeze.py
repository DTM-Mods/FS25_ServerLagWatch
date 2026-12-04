"""Freezes (docs/specs/freeze.md, FRZ): detecting a freeze, the freeze line, the notification, the memory log."""
from harness import check, deliver, new_game, test, translations


# --- detecting a freeze -----------------------------------------------------------------------------------------

@test
def a_freeze_is_more_than_250_ms():
    game = new_game()
    game.update()
    game.update(250)
    check(game.freeze_line() is None, "FRZ-003 a frame of exactly 250 ms is no freeze")
    game.update(16, real=0.25)
    check(game.freeze_line() is None, "FRZ-003 nor exactly 250 ms of real time")
    game.update(251)
    check(game.freeze_line() == "[ServerLagWatch] SERVER FROZE for 251 ms. Slowest script: unknown. Watched scripts: 0 ms, outside: 251 ms",
          f"FRZ-003 a 251 ms frame is a freeze: {game.freeze_line()}")


@test
def real_time_counts_when_dt_is_capped():
    game = new_game()
    game.update()
    game.update(16, real=0.5)
    check(game.freeze() is not None and game.freeze()[0] == 500,
          f"FRZ-003 the game says 16 ms but 500 ms really passed: {game.freeze_line()}")
    game.update(260, real=0.125)
    check(game.freeze()[0] == 260, f"FRZ-003 the game's dt when it is the longer one: {game.freeze_line()}")


@test
def first_update_uses_dt_alone():
    game = new_game()
    game.run("spend(30)")  # loading took 30 s
    game.update(16)
    check(game.freeze_line() is None, "FRZ-002 the first update after loading measures no real time")
    game.update(16)
    check(game.freeze_line() is None, "FRZ-002 the second one measures only from the first")
    game = new_game()
    game.run("spend(30)")
    game.update(300)
    check(game.freeze() is not None and game.freeze()[0] == 300,
          f"FRZ-002 the first update's dt still counts: {game.freeze_line()}")
    game = new_game()
    game.update(16)
    game.run("ServerLagWatch:deleteMap(); spend(30); ServerLagWatch:loadMap('map')")
    check(game.ev("ServerLagWatch.lastUpdateClock") is None, "FRZ-002 PKG-013 unloading the map forgets the last update's time")
    game.update(16)
    check(game.freeze_line() is None and game.ev("countBroadcasts(ServerLagEvent)") == 0,
          f"FRZ-002 the first update of a map loaded later in the same session is no freeze and notifies no one: {game.freeze_line()}")
    game.run("spend(0.3)")
    game.update(16)
    check(game.freeze() is not None and 300 <= game.freeze()[0] < 1000,
          f"FRZ-002 the next update measures real time again: {game.freeze_line()}")


# --- the freeze line --------------------------------------------------------------------------------------------

@test
def culprit_is_the_biggest_total():
    game = new_game()
    culprit = game.culprit_of("""
        s = newSpec("S", {onUpdate = 1/64})
        a = newVehicle("a", {onUpdate = {s}})
        for i = 1, 20 do SpecializationUtil.raiseEvent(a, "onUpdate") end
    """)
    check(culprit == "vehicle/placeable S:onUpdate (a) (slowest one), 312 ms in 20 calls",
          f"FRZ-010 the biggest total with ms in N calls: {culprit}")
    culprit = game.culprit_of('a.cost = 1/8; SpecializationUtil.raiseEvent(a, "onUpdate")')
    check(culprit == "vehicle/placeable S:onUpdate (a), 125 ms in 1 call",
          f"FRZ-010 a total as big as the slowest single call wins, ms in 1 call: {culprit}")


@test
def culprit_is_the_slowest_call_when_bigger():
    game = new_game(setup="MEM_KB = 1000")
    game.run('s = newSpec("S", {onUpdate = 1/8}); a = newVehicle("a", {onUpdate = {s}}); a.alloc = 3072')
    game.update()
    game.run('SpecializationUtil.raiseEvent(a, "onUpdate")')
    game.update()
    culprit = game.culprit_of('b = newVehicle("b", {onUpdate = {newSpec("T", {onUpdate = 1/64})}}); SpecializationUtil.raiseEvent(b, "onUpdate")')
    check(culprit == "S:onUpdate (a), 125 ms, +3 MB",
          f"FRZ-010 a slow call bigger than every total of the frame, with its memory: {culprit}")
    game = new_game()
    game.run('s = newSpec("S", {onUpdate = 1/8}); a = newVehicle("a", {onUpdate = {s}})')
    game.update()
    game.run('SpecializationUtil.raiseEvent(a, "onUpdate")')
    game.update()
    game.update(300)
    check(game.freeze()[1] == "S:onUpdate (a), 125 ms", f"FRZ-010 without a memory readout no MB: {game.freeze_line()}")


@test
def culprit_unknown_without_either():
    game = new_game()
    game.update()
    game.update(400)
    check(game.freeze()[1] == "unknown", f"FRZ-010 nothing timed: unknown: {game.freeze_line()}")
    game.set_language("de")
    game.update(400)
    check(game.freeze()[1] == translations("de")["slw_unknown"],
          f"FRZ-011 the culprit in the server's language: {game.freeze_line()}")


@test
def freeze_line_splits_watched_and_outside():
    game = new_game()
    game.run('s = newSpec("S", {onUpdate = 1/8}); a = newVehicle("a", {onUpdate = {s}})')
    game.update()
    game.run('SpecializationUtil.raiseEvent(a, "onUpdate")')
    game.update(16, real=0.375)
    check(game.freeze_line() == "[ServerLagWatch] SERVER FROZE for 500 ms. Slowest script: vehicle/placeable S:onUpdate (a), 125 ms in 1 call. Watched scripts: 125 ms, outside: 375 ms",
          f"FRZ-011 the freeze line: {game.freeze_line()}")
    game = new_game()
    game.run('s = newSpec("S", {onUpdate = 1/2}); a = newVehicle("a", {onUpdate = {s}})')
    game.run('SpecializationUtil.raiseEvent(a, "onUpdate")')
    game.update(300)  # the first update: dt alone, shorter than the watched 500 ms
    check(game.freeze()[2:] == (300, 0), f"FRZ-011 watched time is at most the freeze: {game.freeze_line()}")


@test
def every_freeze_is_logged():
    game = new_game()
    game.update()
    for _ in range(3):
        game.update(300)
    check(game.count("SERVER FROZE for") == 3, "FRZ-011 three freezes within a second: three log lines")
    check(game.ev("countBroadcasts(ServerLagEvent)") == 1, "FRZ-020 but only one notification")


# --- the players' notification ----------------------------------------------------------------------------------

@test
def notification_at_most_every_10_seconds():
    game = new_game()
    game.update()
    game.run("g_time = 0")
    game.update(300)
    check(game.ev("countBroadcasts(ServerLagEvent)") == 1, "FRZ-020 the first freeze is sent")
    check(game.ev("broadcasts[#broadcasts].ms") == 300, "FRZ-020 with its length in ms")
    game.run("g_time = 300 + 9999 - 300")  # update adds its dt to g_time first
    game.update(300)
    check(game.ev("countBroadcasts(ServerLagEvent)") == 1, "FRZ-020 a freeze 9,999 ms of game time later is not sent")
    game.run("g_time = 300 + 10000 - 300")
    game.update(300)
    check(game.ev("countBroadcasts(ServerLagEvent)") == 2, "FRZ-020 one 10,000 ms later is sent")
    check(game.ev("#notifications") == 0, "FRZ-021 a dedicated server shows no notification itself")


@test
def unloading_forgets_the_last_notification():
    game = new_game()
    game.update()
    game.run("g_time = 50000")
    game.update(300)
    check(game.ev("countBroadcasts(ServerLagEvent)") == 1, "the freeze is sent")
    game.run("ServerLagWatch:deleteMap(); g_time = 0; ServerLagWatch:loadMap('map')")
    check(game.ev("ServerLagWatch.lastNotify == -math.huge"), "FRZ-023 PKG-013 unloading the map forgets the last notification")
    game.update()
    game.update(300)
    check(game.ev("countBroadcasts(ServerLagEvent)") == 2,
          "FRZ-023 the first freeze of the next map is sent, though g_time is less than 10,000 ms past the last one")


@test
def notification_carries_tokens_and_whole_ms():
    game = new_game()
    game.set_language("de")
    game.run("g_currentMission.weedSystem = newUpdater(1/32); g_currentMission.updateables = {}")
    game.run("ServerLagWatch.wrapUpdate(g_currentMission.weedSystem, 'mission.weedSystem')")
    game.update()
    game.run("g_currentMission.weedSystem:update(16)")
    game.update(16, real=0.3)
    event = game.ev("broadcasts[#broadcasts]")
    check(event.ms == 331, f"FRZ-020 the length in whole ms: {event.ms}")
    check(event.culprit == "{slw_baseGame}?: mission.weedSystem:update, {slw_msInOneCall|31}",
          f"FRZ-020 TXT-011 the culprit is sent with its tokens, not in the server's language: {event.culprit}")
    de = translations("de")
    check(game.freeze()[1] == f"{de['slw_baseGame']}?: mission.weedSystem:update, " + de["slw_msInOneCall"].replace("%s", "31"),
          f"TXT-011 the server's log has it in the server's language: {game.freeze_line()}")


@test
def self_hosted_host_sees_it_too():
    game = new_game(dedicated=False)
    game.update()
    game.update(500)
    notes = game.ev("notifications")
    check(len(notes) == 1 and notes[1].kind == "critical" and notes[1].text == "Server froze 0.5 s - unknown",
          f"FRZ-021 the host gets the notification: {[n.text for n in notes.values()]}")
    check(game.ev("countBroadcasts(ServerLagEvent)") == 1, "FRZ-021 and the players are sent it")
    game.update(500)
    check(len(game.ev("notifications")) == 1, "FRZ-020 FRZ-021 the host's notification has the same cooldown")


@test
def player_reads_it_in_their_own_language():
    player = new_game(server=False, lang="de")
    player.run("DECIMAL = ','")
    server = new_game()
    deliver(server, player, 'ServerLagEvent.new(1234, "{slw_mod|FS25_Other}: Listener:update, {slw_msInCalls|300|20}")',
            "ServerLagEvent")
    de = translations("de")
    culprit = de["slw_mod"].replace("%s", "FS25_Other") + ": Listener:update, " + de["slw_msInCalls"].replace("%s", "300", 1).replace("%s", "20", 1)
    expected = de["slw_serverFroze"].replace("%s", "1,2", 1).replace("%s", culprit, 1)
    notes = player.ev("notifications")
    check(len(notes) == 1 and notes[1].text == expected,
          f"FRZ-022 TXT-011 the notification in the player's language and number format: {notes[1].text if len(notes) else None} != {expected}")
    check(notes[1].kind == "critical", "FRZ-022 a critical notification")
    check(player.logged("[ServerLagWatch] " + expected) is not None, "FRZ-022 the same line in the player's log")
    player = new_game(server=False)
    player.run("g_i18n.formatNumber = nil")
    deliver(server, player, 'ServerLagEvent.new(1250, "{slw_unknown}")', "ServerLagEvent")
    check(player.ev("notifications[1].text") == "Server froze 1.2 s - unknown",
          f"FRZ-022 without the game's number format: %.1f: {player.ev('notifications[1].text')}")
    for mission in ("nil", "{}"):
        player = new_game(server=False)
        player.run(f"g_currentMission = {mission}")
        deliver(server, player, 'ServerLagEvent.new(1250, "{slw_unknown}")', "ServerLagEvent")
        check(player.logged("[ServerLagWatch] Server froze 1.2 s - unknown") is not None and player.ev("#notifications") == 0,
              f"FRZ-022 with g_currentMission = {mission} only the log line: {player.logs()}")


# --- memory -----------------------------------------------------------------------------------------------------

@test
def memory_logged_every_minute():
    game = new_game(setup="MEM_KB = 204800")
    for _ in range(299):
        game.update(200)
    game.update(199)
    check(game.logged("Lua memory 200 MB") is None, "FRZ-030 not before 60,000 ms")
    game.update(1)
    check(game.logged("[ServerLagWatch] Lua memory 200 MB") is not None, f"FRZ-030 at 60,000 ms: {game.logs()[-3:]}")
    for _ in range(299):
        game.update(200)
    check(game.count("Lua memory 200 MB") == 1, "FRZ-030 the next one only after another 60,000 ms")
    game.update(200)
    check(game.count("Lua memory 200 MB") == 2, "FRZ-030 the next one after another 60,000 ms")
    game = new_game()
    for _ in range(301):
        game.update(200)
    check(game.count("] Lua memory") == 0, "FRZ-030 without a readout no memory line")


@test
def freeze_time_counts_toward_the_minute():
    game = new_game(setup="MEM_KB = 1024")
    game.update(16)
    game.update(16, real=59.984375)  # one long stall: 59,984.4 ms of real time
    check(game.logged("] Lua memory 1 MB") is not None, "FRZ-030 the minute is server frame time, a stall included")
