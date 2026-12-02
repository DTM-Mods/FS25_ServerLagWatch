"""Texts and languages (docs/specs/text.md, TXT): the translation files, the English fallback and the tokens."""
from harness import LANGUAGES, ROOT, check, new_game, test, translations

PLACEHOLDERS = {"slw_serverFroze": 2, "slw_msInCalls": 2, "slw_farm": 1, "slw_field": 1, "slw_farmland": 1,
                "slw_mod": 1, "slw_msInOneCall": 1}


@test
def a_file_for_every_language_with_every_key():
    files = sorted(p.stem.split("_")[1] for p in (ROOT / "translations").glob("translation_*.xml"))
    check(files == sorted(LANGUAGES), f"TXT-001 one translation file per game language: {files}")
    en = translations("en")
    for lang in LANGUAGES:
        texts = translations(lang)
        check(sorted(texts) == sorted(en), f"TXT-001 translation_{lang}.xml has exactly the English keys")
        check(all(v and v.strip() for v in texts.values()), f"TXT-001 every text in translation_{lang}.xml is filled in")


@test
def translations_keep_the_placeholders():
    en = translations("en")
    for key, text in en.items():
        check(text.count("%s") == PLACEHOLDERS.get(key, 0), f"TXT-002 the English {key} has {PLACEHOLDERS.get(key, 0)} %s")
        check(text.count("%") == text.count("%s"), f"TXT-002 the English {key} has no other % code")
    for lang in LANGUAGES:
        for key, text in translations(lang).items():
            check(text.count("%s") == PLACEHOLDERS.get(key, 0) and text.count("%") == text.count("%s"),
                  f"TXT-002 translation_{lang}.xml {key} keeps the placeholders: {text!r}")


@test
def english_fallback():
    game = new_game(lang=None)
    script_texts = dict(game.ev("ServerLagWatch.TEXTS").items())
    check(script_texts == translations("en"), "TXT-003 the script's English texts are translation_en.xml's")
    check(game.ev("ServerLagWatch.text('slw_field')") == "Field %s", "TXT-003 without a translation: the English text")
    check(game.ev("ServerLagWatch.text('slw_nothing')") == "slw_nothing", "TXT-003 an unknown key shows as the key")
    game.set_language("de")
    de = translations("de")
    check(game.ev("ServerLagWatch.text('slw_field')") == de["slw_field"],
          "TXT-003 the game's translation for this mod (asked under the mod's name) comes first")
    game.run("g_i18n = nil")
    check(game.ev("ServerLagWatch.text('slw_field')") == "Field %s", "TXT-003 without the game's texts: English")


@test
def tokens_become_text():
    game = new_game(lang="de")
    de = translations("de")
    line = game.ev('ServerLagWatch.localize("A {slw_field|14} B {slw_msInCalls|300|20} {slw_other|1} {slw_unknown} {x|y} slw_farm")')
    expected = ("A " + de["slw_field"].replace("%s", "14") + " B " + de["slw_msInCalls"].replace("%s", "300", 1).replace("%s", "20", 1)
                + " {slw_other|1} " + de["slw_unknown"] + " {x|y} slw_farm")
    check(line == expected, f"TXT-010 the mod's tokens become text with their arguments, the rest stays: {line!r}")
    check(game.ev('ServerLagWatch.localize(42)') == "42", "TXT-010 anything that isn't text is turned into text")
