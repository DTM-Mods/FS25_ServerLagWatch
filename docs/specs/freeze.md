# Freezes (FRZ)
The server measures every frame. A frame that takes too long is a freeze: the server writes one line to its log
naming the script that took the most time (see TIME), and every player gets a notification with the same line in
their own language (see TXT). Everything here runs on the server, except where it says "player".

## Detecting a freeze
- ~~**FRZ-001**~~ Retired in 1.6.0.2, replaced by FRZ-003 (a frame of exactly 250 ms counted as a freeze, while
  the README and the description say "longer than a quarter of a second").
- **FRZ-002** The server's first update after the script is loaded has no previous update to measure from and uses
  the game's dt alone. Unloading a map forgets the last update's time, so the first update of a map loaded later in
  the same session (a self-hosted game loading another savegame) also uses the game's dt alone: the time spent in
  the menus and loading is no freeze.
- **FRZ-003** A server frame counts as a freeze when it took more than 250 ms: a frame of exactly 250 ms is none.
  The frame's time is the game's dt or the real time since the server's previous update (getTimeSec), whichever is
  longer, so a long stall counts even though the game caps dt.

## The freeze line
- **FRZ-010** The culprit is the frame's biggest script total (TIME-043) when there is one and it is not smaller than
  the slowest single call remembered (TIME-050): `<name>, X ms in N calls`, or `<name>, X ms in 1 call` for one
  call. Otherwise it is the slowest single call: `<name>, X ms`, followed by `, +N MB` when its Lua memory was
  measured. With neither, the culprit is "unknown".
- **FRZ-011** Every freeze writes `[ServerLagWatch] SERVER FROZE for D ms. Slowest script: C. Watched scripts: W ms,
  outside: O ms` to the server log, with C in the server's language, W the frame's watched time (TIME-041) but at
  most D, and O = D - W. There is no cooldown on the log line.

## The players' notification
- **FRZ-020** On a freeze the server sends the freeze (its length in whole ms and the culprit with its tokens) to
  every player, at most once per 10,000 ms of game time (g_time); freezes in between are only logged.
- **FRZ-021** On a self-hosted game (no dedicated server) the host sees the notification too, at the same time;
  a dedicated server shows none.
- **FRZ-022** A player shows the freeze as a critical in-game notification `Server froze S s - C` in their own
  language: S is the length in seconds with one decimal, written by the game's number format of the player's
  language (`%.1f` when the game has none), and C is the culprit in the player's language. The same line goes to
  the player's log, which is all that happens when there is no mission or it takes no notifications.
- **FRZ-023** Unloading the map forgets when the last notification was sent, so the first freeze of a map loaded
  later in the same session is sent even when the game time (g_time) is less than 10,000 ms past the last one.

## Memory
- **FRZ-030** Every 60,000 ms of server frame time (FRZ-003) the server logs `[ServerLagWatch] Lua memory N MB` when
  the game gives a Lua memory readout (collectgarbage "count"); without one it logs nothing.
