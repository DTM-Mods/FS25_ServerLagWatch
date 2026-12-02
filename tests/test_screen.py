"""Screen messages (docs/specs/screen.md, SCR): the big red letters, recorded from the draw calls."""
from harness import check, deliver, new_game, test, translations


def draw(game):
    game.run("clearDrawn(); ServerLagWatch:draw()")
    return list(game.ev("drawn").values())


def look(d):
    return (round(d.x, 6), round(d.y, 6), d.size, d.text, d.bold, d.align, d.valign, d.r, d.g, d.b, d.a)


def check_big_letters(game, text, what):
    calls = draw(game)
    check(len(calls) == 2, f"{what}: two texts are drawn: {[c.text for c in calls]}")
    check(look(calls[0]) == (0.503, 0.496, 0.1, text, True, 1, 1, 0, 0, 0, 0.8),
          f"SCR-002 {what}: first the shadow, black at 80 %, 0.03 and 0.04 of the size to the right and down: {look(calls[0])}")
    check(look(calls[1]) == (0.5, 0.5, 0.1, text, True, 1, 1, 1, 0, 0, 1),
          f"SCR-001 SCR-004 {what}: red, bold, centered on the middle of the screen, 0.1 of the screen height: {look(calls[1])}")
    state = game.ev("textState")
    check(not state.bold and state.align == 0 and state.valign == 0 and list(state.color.values()) == [1, 1, 1, 1],
          f"SCR-003 {what}: the text settings go back to white, left, baseline, not bold")


@test
def save_message_look():
    server = new_game()
    player = new_game(server=False)
    deliver(server, player, "ServerSaveEvent.new(true)", "ServerSaveEvent")
    check_big_letters(player, "SERVER SAVE", "SCR-001 the save message")
    player.set_language("de")
    check(draw(player)[1].text == translations("de")["slw_serverSave"], "SCR-001 the save message in the player's language")


@test
def lag_message_look():
    server = new_game()
    player = new_game(server=False, lang="de")
    deliver(server, player, "ServerHeartbeatEvent.new()", "ServerHeartbeatEvent")
    player.update(16, real=3)
    check_big_letters(player, "SERVER LAG WATCH", "SCR-004 the lag message, the same in every language")


@test
def save_message_wins():
    server = new_game()
    player = new_game(server=False)
    check(draw(player) == [], "SCR-005 with no message up nothing is drawn")
    deliver(server, player, "ServerHeartbeatEvent.new()", "ServerHeartbeatEvent")
    player.update(16, real=3)
    deliver(server, player, "ServerSaveEvent.new(true)", "ServerSaveEvent")
    check(player.ev("ServerLagWatch.lagShownAt ~= nil"), "both messages are up")
    check([d.text for d in draw(player)] == ["SERVER SAVE", "SERVER SAVE"], "SCR-005 only the save message shows")
