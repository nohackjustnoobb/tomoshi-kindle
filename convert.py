"""Build a Kindle lookup dictionary from a Tomoshi open-data SQLite file."""

import argparse
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from html import escape
from itertools import groupby, islice
from operator import itemgetter
from os.path import expanduser
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from inflections import CONJUGATING, conjugate

SOURCE = "https://github.com/tomoshi-app/tomoshi-dict-data"
INDEX = "Japanese"
ENTRIES_PER_FILE = 5_000
KINDLE_NS = "https://kindlegen.s3.amazonaws.com/AmazonKindlePublishingGuidelines.pdf"


@dataclass(frozen=True)
class Language:
    tag: str
    name: str
    table: str | None = None


LANGUAGES = {
    "en": Language("en", "English"),
    "ja": Language("ja", "Japanese"),
    "zh-CN": Language("zh-CN", "Simplified Chinese", "zh_defs"),
    "zh-TW": Language("zh-TW", "Traditional Chinese", "zh_defs_zhtw"),
}
LANGUAGE_ALIASES = {
    "en": "en",
    "ja": "ja",
    "zh-cn": "zh-CN",
    "zh-hans": "zh-CN",
    "zh-tw": "zh-TW",
    "zh-hant": "zh-TW",
}


@dataclass(frozen=True, slots=True)
class Entry:
    heading: str
    definitions: str
    conjugating_pos: frozenset[str]
    search_only_forms: frozenset[str]


def format_sense(glosses: list[str], pos: list[str], note: str | None) -> str:
    labels = f"<i>({escape(', '.join(pos))})</i> " if pos else ""
    definition = escape("; ".join(dict.fromkeys(glosses)))
    note_html = f"<br /><small>{escape(note)}</small>" if note else ""
    return f"{labels}{definition}{note_html}"


def render_entry(raw: str, translations: str | None, language: Language) -> Entry:
    entry = json.loads(raw)
    target = json.loads(translations) if translations else {}
    kanji = "・".join(form["text"] for form in entry["kanji"])
    kana = "・".join(form["text"] for form in entry["kana"])
    heading = f"{kanji} 【{kana}】" if kanji and kana else kanji or kana
    conjugating_pos = frozenset(
        pos for sense in entry["senses"] for pos in sense["pos"] if pos in CONJUGATING
    )

    definitions = []
    if language.tag == "ja":
        glosses = (text for source_glosses in target for text in source_glosses)
        definitions = [escape(text) for text in dict.fromkeys(glosses)]
    else:
        for index, sense in enumerate(entry["senses"]):
            if language.tag == "en":
                glosses = [
                    gloss["text"]
                    for gloss in sense["glosses"]
                    if gloss["lang"] == "eng"
                ]
                note = sense["notes"]
            else:
                translated_sense = target.get("senses", {}).get(str(index), {})
                glosses = [
                    gloss["text"] for gloss in translated_sense.get("glosses", [])
                ]
                note = translated_sense.get("notes")
            if glosses:
                definitions.append(format_sense(glosses, sense["pos"], note))

    if len(definitions) == 1:
        definition_html = f"<p>{definitions[0]}</p>"
    elif definitions:
        definition_html = "".join(
            f"<p>{i}. {text}</p>" for i, text in enumerate(definitions, 1)
        )
    else:
        definition_html = ""
    search_only_forms = frozenset(
        form["text"]
        for spelling in ("kanji", "kana")
        for form in entry[spelling]
        if any(info.startswith("search-only ") for info in form.get("info", []))
    )
    return Entry(heading, definition_html, conjugating_pos, search_only_forms)


def load_entries(db: sqlite3.Connection, language: Language) -> dict[str, Entry]:
    if language.tag == "en":
        rows = db.execute("SELECT id, data, NULL FROM entries")
    elif language.tag == "ja":
        rows = db.execute("""
            SELECT e.id, e.data, json_group_array(json(d.glosses))
                FILTER (WHERE d.glosses IS NOT NULL)
            FROM entries AS e LEFT JOIN jpn_defs AS d ON d.entry_id = e.id
            GROUP BY e.id
        """)
    else:
        rows = db.execute(
            f"""
            SELECT e.id, e.data, d.data
            FROM entries AS e LEFT JOIN {language.table} AS d
                ON d.entry_id = e.id AND d.locale = ?
        """,
            (language.tag,),
        )

    entries = {}
    for entry_id, raw, translation in rows:
        entry = render_entry(raw, translation, language)
        if entry.definitions:
            entries[entry_id] = entry
    return entries


def lookup_entries(db: sqlite3.Connection, entries: dict[str, Entry]) -> Iterator[str]:
    rows = db.execute("""
        SELECT text, entry_id FROM forms WHERE text <> ''
        ORDER BY text, is_common DESC, entry_id
    """)
    for headword, group in groupby(rows, key=itemgetter(0)):
        ids = dict.fromkeys(entry_id for _, entry_id in group)
        matches = [entries[entry_id] for entry_id in ids if entry_id in entries]
        if not matches:
            continue

        inflections = set()
        for entry in matches:
            if entry.conjugating_pos and headword not in entry.search_only_forms:
                inflections.update(conjugate(headword, entry.conjugating_pos))
        aliases = ""
        if inflections:
            forms = "".join(
                f'<idx:iform value="{escape(form)}" exact="yes" />'
                for form in sorted(inflections)
            )
            aliases = f"<idx:infl>{forms}</idx:infl>"

        details = []
        for entry in matches:
            heading = ""
            if entry.heading != headword or len(matches) > 1:
                heading = f'<p><b lang="ja">{escape(entry.heading)}</b></p>'
            details.append(heading + entry.definitions)

        label = escape(headword)
        yield (
            f'<idx:entry name="{INDEX}" scriptable="yes" spell="yes"><idx:short>'
            f'<idx:orth value="{label}"><b lang="ja">{label}</b>{aliases}</idx:orth>'
            f"{''.join(details)}</idx:short></idx:entry>\n"
        )


def html_page(title: str, body: str, language: Language) -> str:
    return f"""<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:idx="{KINDLE_NS}"
      xmlns:mbp="{KINDLE_NS}" xml:lang="{language.tag}">
<head><meta http-equiv="Content-Type" content="text/html; charset=utf-8" />
<title>{escape(title)}</title></head>
<body>{body}</body>
</html>
"""


def write_opf(
    directory: Path, files: list[str], title: str, language: Language
) -> Path:
    manifest = "\n".join(
        f'<item id="part-{i}" href="{file}" media-type="application/xhtml+xml" />'
        for i, file in enumerate(files)
    )
    spine = "\n".join(f'<itemref idref="part-{i}" />' for i in range(len(files)))
    identifier = uuid5(NAMESPACE_URL, f"{SOURCE}#{language.tag}")
    opf = directory / "dictionary.opf"
    opf.write_text(
        f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="book-id" version="2.0">
<metadata>
  <dc:title xmlns:dc="http://purl.org/dc/elements/1.1/">{escape(title)}</dc:title>
  <dc:language xmlns:dc="http://purl.org/dc/elements/1.1/">{language.tag}</dc:language>
  <dc:identifier xmlns:dc="http://purl.org/dc/elements/1.1/" id="book-id">urn:uuid:{identifier}</dc:identifier>
  <x-metadata>
    <DictionaryInLanguage>ja</DictionaryInLanguage>
    <DictionaryOutLanguage>{language.tag}</DictionaryOutLanguage>
    <DefaultLookupIndex>{INDEX}</DefaultLookupIndex>
  </x-metadata>
</metadata>
<manifest>
{manifest}
</manifest>
<spine>
{spine}
</spine>
<guide>
  <reference type="index" title="Dictionary entries" href="{files[1]}" />
</guide>
</package>
""",
        encoding="utf-8",
    )
    return opf


def write_manuscript(
    db: sqlite3.Connection, directory: Path, language: Language
) -> Path:
    entries = load_entries(db, language)
    if not entries:
        raise ValueError(f"the database has no {language.name} definitions")

    title = (
        f"Tomoshi Japanese–{language.name} Dictionary"
        if language.tag != "ja"
        else "Tomoshi Japanese Dictionary"
    )
    notice = f"""
<h1>{escape(title)}</h1>
<p>Dictionary data from <a href="{SOURCE}">Tomoshi (Y1Z)</a>.
JMdict data © the <a href="https://www.edrdg.org/edrdg/licence.html">Electronic Dictionary Research and Development Group</a>.
Tomoshi's derived content © Y1Z.</p>
"""
    if language.tag == "ja":
        notice += """
<p>Some Japanese definitions © <a href="https://ja.wiktionary.org/">Japanese Wiktionary contributors</a>,
extracted by Wiktextract via <a href="https://kaikki.org/">kaikki.org</a>.</p>
"""
    notice += f"""
<p>Licensed under <a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a>.
See the <a href="{SOURCE}/blob/main/NOTICE.md">source attribution notices</a>.</p>
<p>Adapted from SQLite to Kindle dictionary entries. Lookups include source spellings and
readings plus generated common Japanese conjugations.</p>
"""
    files = ["credits.xhtml"]
    (directory / files[0]).write_text(
        html_page(title, notice, language), encoding="utf-8"
    )

    count = 0
    markup = lookup_entries(db, entries)
    for chunk in iter(lambda: list(islice(markup, ENTRIES_PER_FILE)), []):
        name = f"entries-{len(files):03}.xhtml"
        body = "<mbp:frameset>\n" + "".join(chunk) + "</mbp:frameset>"
        (directory / name).write_text(
            html_page(title, body, language), encoding="utf-8"
        )
        files.append(name)
        count += len(chunk)
    if not count:
        raise ValueError("no lookup forms matched the entries with definitions")
    print(f"Prepared {count:,} lookup keys for {len(entries):,} entries.", flush=True)
    return write_opf(directory, files, title, language)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, help="decompressed tomoshi-dict-open.db")
    parser.add_argument(
        "target_lang",
        metavar="LANG",
        help="en, ja, zh-CN (zh-Hans), or zh-TW (zh-Hant)",
    )
    parser.add_argument("-o", "--output", type=Path, help="output .mobi path")
    parser.add_argument(
        "--compiler", default="kindling-cli", help="path to the Kindling compiler"
    )
    args = parser.parse_args()
    language_key = LANGUAGE_ALIASES.get(args.target_lang.lower())
    if language_key is None:
        parser.error("LANG must be en, ja, zh-CN (zh-Hans), or zh-TW (zh-Hant)")

    database = args.database.expanduser().resolve()
    if not database.is_file():
        parser.error(f"SQLite file not found: {database}")
    output = args.output or Path(f"{database.stem}.ja-{language_key}.mobi")
    output = output.expanduser().absolute()
    if output.suffix.lower() != ".mobi" or output.resolve() == database:
        parser.error("output must be a .mobi path distinct from the SQLite input")
    if output.exists() and output.samefile(database):
        parser.error("the MOBI output refers to the SQLite input")
    compiler = shutil.which(expanduser(args.compiler))
    if compiler is None:
        parser.error(
            "Kindling compiler not found. Install kindling-cli or pass --compiler PATH."
        )

    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            prefix=".tomoshi-kindle-", dir=output.parent
        ) as directory:
            workdir = Path(directory)
            with closing(
                sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)
            ) as db:
                opf = write_manuscript(db, workdir, LANGUAGES[language_key])
            mobi = workdir / "dictionary.mobi"
            subprocess.run([compiler, "build", str(opf), "-o", str(mobi)], check=True)
            if not mobi.is_file() or mobi.stat().st_size == 0:
                raise ValueError("Kindling did not create a MOBI file")
            mobi.replace(output)
    except (OSError, ValueError, sqlite3.Error, subprocess.CalledProcessError) as error:
        print(f"Conversion failed: {error}", file=sys.stderr)
        return 1

    print(f"Created {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
