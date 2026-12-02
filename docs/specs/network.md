# Network events (NET)
The server tells the players about freezes, saves and that it is still alive with three events. Players never
send anything.

## Events
- **NET-001** `ServerLagEvent` carries the freeze length (int32, ms) and then the culprit line with its tokens
  (string); a player who receives it shows the notification (FRZ-022).
- **NET-002** `ServerSaveEvent` carries one bool: true when the save starts, false when it is done; a player who
  receives it puts the save message up or asks for it to come down (SAVE-040).
- **NET-003** `ServerHeartbeatEvent` carries no data; a player who receives it notes the time (LAG-002).
- **NET-004** Each event only acts when it comes from the server (the connection is the server's); from anyone else
  it is ignored.
