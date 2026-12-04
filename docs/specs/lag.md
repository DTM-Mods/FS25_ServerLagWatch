# Server not answering (LAG)
The server sends every player a small heartbeat each second. When a player's game hears nothing for a few seconds,
the server is frozen or the connection is gone, and big red "SERVER LAG WATCH" letters (see SCR) show until the
heartbeats come back.

## Heartbeat
- **LAG-001** The server sends every player a heartbeat once 1,000 ms of real time (getTimeSec) have passed since
  the last one, checked at every server update; the first update sends one.
- **LAG-002** A player notes the real time at which each heartbeat from the server arrives.

## The message
- **LAG-003** When no heartbeat has arrived for 3,000 ms, the player shows the "SERVER LAG WATCH" letters and logs
  `[ServerLagWatch] No word from the server for X s` once.
- **LAG-004** Once heartbeats arrive again, the letters come down, but not before they showed for 2,000 ms; the log
  then says `[ServerLagWatch] Server answering again after X s` (X: LAG-006).
- **LAG-005** There are no lag letters before the first heartbeat has arrived, and never on the server or the host
  of a self-hosted game.
- **LAG-006** X in `Server answering again after X s` is the real time from the last heartbeat before the silence to
  the first heartbeat after it, with one decimal: neither the 2,000 ms the letters stay up at least (LAG-004) nor a
  slow frame of the player's own game when the letters went up adds to it.
