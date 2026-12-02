"""Network events (docs/specs/network.md, NET): what each event writes, in which order, and who accepts it."""
from harness import check, deliver, new_game, test


@test
def lag_event_stream():
    server = new_game()
    player = new_game(server=False)
    written = deliver(server, player, 'ServerLagEvent.new(1234, "{slw_unknown}")', "ServerLagEvent")
    check(written == [("int32", 1234), ("string", "{slw_unknown}")], f"NET-001 int32 ms, then the culprit string: {written}")
    check(player.ev("notifications[1].text") == "Server froze 1.2 s - unknown", "NET-001 the player shows the notification")


@test
def save_event_stream():
    server = new_game()
    player = new_game(server=False)
    written = deliver(server, player, "ServerSaveEvent.new(true)", "ServerSaveEvent")
    check(written == [("bool", True)], f"NET-002 one bool, true when the save starts: {written}")
    check(player.ev("ServerLagWatch.saveShownAt ~= nil"), "NET-002 the player puts the message up")
    written = deliver(server, player, "ServerSaveEvent.new(false)", "ServerSaveEvent")
    check(written == [("bool", False)], f"NET-002 false when it is done: {written}")
    check(player.ev("ServerLagWatch.saveHideRequested == true"), "NET-002 the player asks for it to come down")


@test
def heartbeat_event_stream():
    server = new_game()
    player = new_game(server=False)
    written = deliver(server, player, "ServerHeartbeatEvent.new()", "ServerHeartbeatEvent")
    check(written == [], f"NET-003 the heartbeat carries no data: {written}")
    check(player.ev("ServerLagWatch.lastHeartbeat ~= nil"), "NET-003 the player notes it")


@test
def events_only_from_the_server():
    server = new_game()
    player = new_game(server=False)
    deliver(server, player, 'ServerLagEvent.new(1234, "{slw_unknown}")', "ServerLagEvent", from_server=False)
    check(player.ev("#notifications") == 0, "NET-004 a freeze from someone else is ignored")
    deliver(server, player, "ServerSaveEvent.new(true)", "ServerSaveEvent", from_server=False)
    check(player.ev("ServerLagWatch.saveShownAt == nil"), "NET-004 a save from someone else is ignored")
    deliver(server, player, "ServerHeartbeatEvent.new()", "ServerHeartbeatEvent", from_server=False)
    check(player.ev("ServerLagWatch.lastHeartbeat == nil"), "NET-004 a heartbeat from someone else is ignored")
