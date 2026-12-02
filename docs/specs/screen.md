# Screen messages (SCR)
The two big messages in the middle of every player's screen: "SERVER SAVE" while the server saves (see SAVE) and
"SERVER LAG WATCH" while the server doesn't answer (see LAG). Both look the same: big red bold letters with a dark
shadow.

## Look
- **SCR-001** The save message is the `slw_serverSave` text in the player's language ("SERVER SAVE" in English),
  bold, red (1, 0, 0, 1), centered horizontally and vertically on the middle of the screen (0.5, 0.5), 0.1 of the
  screen height tall.
- **SCR-002** Under the letters, drawn first, is the same text in black at 80 % (0, 0, 0, 0.8), moved right by
  0.03 and down by 0.04 of the text size.
- **SCR-003** After drawing, the text settings go back to the game's defaults: white, left aligned, baseline, not
  bold.
- **SCR-004** The lag message is "SERVER LAG WATCH", the mod's name, in every language, in the same look.
- **SCR-005** While both are up, only the save message shows (a save freezes the server too); with neither up,
  nothing is drawn.
- **SCR-006** The letters are big and easy to read on screen (capitals about an inch tall on a 27" 1440p screen)
  and don't hide the game for longer than the message lasts. [manual]
