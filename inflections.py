"""Common modern Japanese inflections for Kindle lookup."""

GODAN = {
    "う": ("わ", "い", "え", "お", "って"),
    "く": ("か", "き", "け", "こ", "いて"),
    "ぐ": ("が", "ぎ", "げ", "ご", "いで"),
    "す": ("さ", "し", "せ", "そ", "して"),
    "つ": ("た", "ち", "て", "と", "って"),
    "ぬ": ("な", "に", "ね", "の", "んで"),
    "ぶ": ("ば", "び", "べ", "ぼ", "んで"),
    "む": ("ま", "み", "め", "も", "んで"),
    "る": ("ら", "り", "れ", "ろ", "って"),
}
GODAN_CLASSES = {
    f"Godan verb with '{roman}' ending": kana
    for roman, kana in zip(
        ("u", "ku", "gu", "su", "tsu", "nu", "bu", "mu", "ru"), GODAN
    )
}
ICHIDAN = {"Ichidan verb", "Ichidan verb - kureru special class"}
SURU = {"suru verb - included", "suru verb - special class"}
SURU_NOUN = "noun or participle which takes the aux. verb suru"
IKU = "Godan verb - Iku/Yuku special class"
KURU = "Kuru verb - special class"
ADJECTIVE = "adjective (keiyoushi)"
YOI = "adjective (keiyoushi) - yoi/ii class"
CONJUGATING = (
    ICHIDAN | SURU | GODAN_CLASSES.keys() | {SURU_NOUN, IKU, KURU, ADJECTIVE, YOI}
)


def verb_forms(negative: str, polite: str, te: str) -> tuple[str, ...]:
    past = te[:-1] + ("だ" if te.endswith("で") else "た")
    return (
        negative + "ない",
        negative + "なかった",
        polite + "ます",
        polite + "ました",
        polite + "ません",
        polite + "ませんでした",
        te,
        past,
        past + "ら",
    )


def conjugate(form: str, parts_of_speech: frozenset[str]) -> set[str]:
    forms: set[str] = set()
    stem, ending = form[:-1], form[-1]

    if ending == "る" and parts_of_speech & ICHIDAN:
        forms.update(verb_forms(stem, stem, stem + "て"))
        forms.update((stem + "れば", stem + "よう", stem + "られる"))

    if parts_of_speech & (SURU | {SURU_NOUN}) and form.endswith("する"):
        stem_suru = form[:-2]
        forms.update(verb_forms(stem_suru + "し", stem_suru + "し", stem_suru + "して"))
        forms.update((stem_suru + "すれば", stem_suru + "しよう", stem_suru + "される"))
    elif SURU_NOUN in parts_of_speech:
        forms.add(form + "する")
        forms.update(verb_forms(form + "し", form + "し", form + "して"))

    if KURU in parts_of_speech and form[-2:] in {"くる", "来る", "來る"}:
        prefix = form[:-2]
        kanji = form[-2] if form[-2] != "く" else ""
        negative = prefix + (kanji or "こ")
        polite = prefix + (kanji or "き")
        forms.update(verb_forms(negative, polite, polite + "て"))
        forms.update((prefix + (kanji or "く") + "れば", negative + "よう"))

    if ending in GODAN and (
        any(GODAN_CLASSES.get(pos) == ending for pos in parts_of_speech)
        or (IKU in parts_of_speech and ending == "く")
    ):
        negative, polite, conditional, volitional, te = GODAN[ending]
        if IKU in parts_of_speech and ending == "く":
            te = "って"
        forms.update(verb_forms(stem + negative, stem + polite, stem + te))
        forms.update((stem + conditional + "ば", stem + volitional + "う"))

    if ending == "い" and parts_of_speech & {ADJECTIVE, YOI}:
        adjective_stem = stem
        if YOI in parts_of_speech and form.endswith("いい"):
            adjective_stem = form[:-2] + "よ"
        suffixes = ("く", "くて", "くない", "くなかった", "かった", "ければ")
        forms.update(adjective_stem + suffix for suffix in suffixes)

    forms.discard(form)
    return forms
