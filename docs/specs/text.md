# Texts and languages (TXT)
Everything a player reads is in `translations/translation_XX.xml`, in all 27 game languages. A freeze line is built
on the server but read by players with different languages: the server writes the translatable parts as tokens,
and each game turns them into its own language. Script and class names stay as they are.

## Translations
- **TXT-001** There is a translation file for each of the 27 game languages (br, cs, ct, cz, da, de, ea, en, es,
  fc, fi, fr, hu, id, it, jp, kr, nl, no, pl, pt, ro, ru, sv, tr, uk, vi), and each has exactly the keys of the
  English file, every one with a text.
- **TXT-002** Every translation keeps the placeholders of the English text: two `%s` in `slw_serverFroze` and
  `slw_msInCalls`, one in `slw_farm`, `slw_field`, `slw_farmland`, `slw_mod` and `slw_msInOneCall`, none in the
  others.
- **TXT-003** The script's English texts are the texts of translation_en.xml, key for key. A text is read from the
  game's translations for this mod; when the game has none for the key, the script's English text is used, and an
  unknown key shows as the key itself.

## Tokens
- **TXT-010** The server writes a translatable part as a token `{key|arg|arg}`; turning a line into text replaces
  every token of the mod's keys with that key's text in this game's language, with the arguments filled in, and
  leaves the rest of the line and any other `{...}` as it is.
- **TXT-011** The server log uses the server's language and each player's notification uses the player's own
  language, from the same line the server sent.
