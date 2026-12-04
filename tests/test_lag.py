"""Server not answering (docs/specs/lag.md, LAG): the heartbeat and the "SERVER LAG WATCH" letters."""
from harness import check, deliver, new_game, test


def lag_shown(game):
    game.run("clearDrawn(); ServerLagWatch:draw()")
    return [d.text for d in game.ev("drawn").values()] == ["SERVER LAG WATCH", "SERVER LAG WATCH"]


def heartbeat(server, player, from_server=True):
    deliver(server, player, "ServerHeartbeatEvent.new()", "ServerHeartbeatEvent", from_server=from_server)


@test
def server_sends_a_heartbeat_every_second():
    game = new_game()
    game.update()
    check(game.ev("countBroadcasts(ServerHeartbeatEvent)") == 1, "LAG-001 the first update sends a heartbeat")
    game.update(16, real=1 - 1 / 1024)
    check(game.ev("countBroadcasts(ServerHeartbeatEvent)") == 1, "LAG-001 not again before 1,000 ms")
    game.update(16, real=1 / 1024)
    check(game.ev("countBroadcasts(ServerHeartbeatEvent)") == 2, "LAG-001 again at 1,000 ms of real time")
    game.update(16, real=5)
    check(game.ev("countBroadcasts(ServerHeartbeatEvent)") == 3, "LAG-001 one per update at most, after a stall")


@test
def player_notes_the_heartbeat_time():
    server = new_game()
    player = new_game(server=False)
    player.run("spend(7)")
    heartbeat(server, player)
    check(player.ev("ServerLagWatch.lastHeartbeat == NOW"), "LAG-002 NET-003 the player notes the real time it arrived")


@test
def lag_letters_after_3_silent_seconds():
    server = new_game()
    player = new_game(server=False)
    heartbeat(server, player)
    player.update(16, real=3 - 1 / 1024)
    check(not lag_shown(player), "LAG-003 not before 3,000 ms without a heartbeat")
    player.update(16, real=1 / 1024)
    check(lag_shown(player), "LAG-003 the letters show after 3,000 ms without a heartbeat")
    check(player.logged("[ServerLagWatch] No word from the server for 3.0 s") is not None, f"LAG-003 and the log says so: {player.logs()}")
    player.update(16, real=1)
    check(player.count("No word from the server") == 1, "LAG-003 once")


@test
def lag_letters_come_down_when_heartbeats_return():
    server = new_game()
    player = new_game(server=False)
    heartbeat(server, player)
    player.update(16, real=3)
    check(lag_shown(player), "the letters are up")
    player.update(16, real=0.5)
    heartbeat(server, player)
    player.update(16, real=1.5 - 1 / 1024)
    check(lag_shown(player), "LAG-004 they stay up for at least 2,000 ms")
    player.update(16, real=1 / 1024)
    check(not lag_shown(player), "LAG-004 then they come down")
    check(player.logged("[ServerLagWatch] Server answering again after 3.5 s") is not None,
          f"LAG-004 LAG-006 the log says how long the server said nothing, not how long the letters showed: {player.logs()}")
    heartbeat(server, player)
    player.update(16, real=2.5)
    check(not lag_shown(player), "LAG-004 heartbeats within 3 s keep them down")


@test
def answering_again_after_the_real_silence():
    server = new_game()
    player = new_game(server=False)
    heartbeat(server, player)
    player.update(16, real=5)  # the player's own game hitched: the letters go up 5 s after the last heartbeat
    check(lag_shown(player), "the letters are up")
    player.update(16, real=0.5)
    heartbeat(server, player)  # the server answers 5.5 s after its last heartbeat
    player.update(16, real=1)
    heartbeat(server, player)
    player.update(16, real=0.5)  # up for 2 s: the come-down time is not the answer time
    check(not lag_shown(player), "the letters come down")
    check(player.logged("[ServerLagWatch] Server answering again after 5.5 s") is not None,
          f"LAG-006 from the last heartbeat before the silence to the first one after it: {player.logs()}")
    player.run("clearLogs()")
    heartbeat(server, player)
    player.update(16, real=3)
    check(lag_shown(player), "a second silence puts the letters up again")
    player.update(16, real=1)
    heartbeat(server, player)  # 4 s
    player.update(16, real=0.5)
    player.update(16, real=3)  # silent again while the letters are still up
    player.update(16, real=0.375)
    heartbeat(server, player)  # 3.875 s after the one before
    player.update(16, real=2)
    check(player.logged("[ServerLagWatch] Server answering again after 3.9 s") is not None
          and player.count("Server answering again") == 1,
          f"LAG-006 a silence that starts again while the letters are up is measured on its own: {player.logs()}")


@test
def no_lag_letters_without_heartbeat_or_on_the_server():
    player = new_game(server=False)
    for _ in range(10):
        player.update(16, real=1)
    check(not lag_shown(player) and player.logged("No word") is None, "LAG-005 no letters before the first heartbeat")
    server = new_game()
    host = new_game(dedicated=False)
    heartbeat(server, host)
    check(host.ev("ServerLagWatch.lastHeartbeat ~= nil"), "the host got a heartbeat")
    for _ in range(10):
        host.update(16, real=1)
    check(not lag_shown(host) and host.logged("No word") is None, "LAG-005 never on the host of a self-hosted game")
