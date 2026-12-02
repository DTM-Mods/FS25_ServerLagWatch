# Specs

What Server Lag Watch must do, as numbered requirements. The offline tests in `tests/` name the IDs they check
(`python tests/run_all.py`); `spec_coverage.py` lists the requirements no test covers (DTM-Mods/.github,
`ci/README.md`, section "Specs"), and the CI build runs it with `spec-check: strict`.

New work starts here: change the spec first, then the code and the tests. A requirement that is dropped is
struck through and stays (`~~**FRZ-012**~~ Retired in 1.7.0.0, replaced by FRZ-031.`); its number is never used again.

| File | Area | IDs |
|------|------|-----|
| [freeze.md](freeze.md) | Freezes: when a frame counts as one, the freeze line in the server log, the players' notification, the memory log | `FRZ-` |
| [timing.md](timing.md) | What is timed (vehicle and placeable scripts, mod updates, updateables, managers), frame totals, slow calls and their names | `TIME-` |
| [save.md](save.md) | The server save: start, blocking saves, end, save steps and file writes, the players' save message | `SAVE-` |
| [lag.md](lag.md) | The heartbeat and the "SERVER LAG WATCH" message when the server stops answering | `LAG-` |
| [screen.md](screen.md) | The big red letters in the middle of the screen | `SCR-` |
| [text.md](text.md) | Translations, the English fallback and the tokens that let each player read a line in their own language | `TXT-` |
| [network.md](network.md) | The three network events and who accepts them | `NET-` |
| [package.md](package.md) | modDesc, shipped files, the numbers in the docs, loading and unloading a map | `PKG-` |

Tags at the end of a requirement: `[manual]` only checkable in the game (no test needed), `[todo]` planned, not built.

Written in American English, like everything the player reads (color, center, meter; cover crop, not `catch crop`):
the spec check reports British spellings and terms.
