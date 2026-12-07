# Tomoshi Kindle dictionary converter

Convert the Tomoshi open-data SQLite database into a Japanese lookup dictionary for an e-ink Kindle.

## Download and install

Download the MOBI for your preferred definition language from the [latest GitHub release](https://github.com/nohackjustnoobb/tomoshi-kindle/releases/latest).

| Definition language | MOBI download                                                                                                                           |
| ------------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| English             | [tomoshi-kindle.ja-en.mobi](https://github.com/nohackjustnoobb/tomoshi-kindle/releases/latest/download/tomoshi-kindle.ja-en.mobi)       |
| Japanese            | [tomoshi-kindle.ja-ja.mobi](https://github.com/nohackjustnoobb/tomoshi-kindle/releases/latest/download/tomoshi-kindle.ja-ja.mobi)       |
| Simplified Chinese  | [tomoshi-kindle.ja-zh-CN.mobi](https://github.com/nohackjustnoobb/tomoshi-kindle/releases/latest/download/tomoshi-kindle.ja-zh-CN.mobi) |
| Traditional Chinese | [tomoshi-kindle.ja-zh-TW.mobi](https://github.com/nohackjustnoobb/tomoshi-kindle/releases/latest/download/tomoshi-kindle.ja-zh-TW.mobi) |

Copy the MOBI via USB to your Kindle's `documents/dictionaries` folder. Choose it under **Settings → Language and Dictionaries → Dictionaries → Japanese**, then long-press a word in a Japanese ebook.

Each dictionary includes attribution and a description of the conversion. The exported data is CC BY-SA 4.0. See the [Tomoshi license](https://github.com/tomoshi-app/tomoshi-dict-data/blob/main/LICENSE.md) and [attribution notices](https://github.com/tomoshi-app/tomoshi-dict-data/blob/main/NOTICE.md).

## Build a dictionary manually

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and put [Kindling's command-line binary](https://github.com/open-greek/kindling/releases) on your PATH as `kindling-cli`. You can also give the binary's path with `--compiler`. The converter uses only the Python standard library.
2. Download `tomoshi-dict-open.db.zst` from the [Tomoshi data releases](https://github.com/tomoshi-app/tomoshi-dict-data/releases). Check its checksum against the release notes and decompress it with `zstd`.
3. Run the converter with the path to the decompressed file and the language you want to read definitions in.

```sh
zstd -d tomoshi-dict-open.db.zst
uv run convert.py /path/to/tomoshi-dict-open.db zh-TW -o japanese-traditional-chinese.mobi
```

Choose `en` for English, `ja` for Japanese, `zh-CN` (or `zh-Hans`) for Simplified Chinese, or `zh-TW` (or `zh-Hant`) for Traditional Chinese. Without `-o`, the CLI writes `<database-stem>.ja-<language>.mobi` to the current directory. It accepts the Tomoshi open-data schema and indexes Japanese spellings, readings, and common modern conjugations. The first two arguments always refer to the SQLite input and the language of the definitions.

For a desktop check, use `kindling-cli lookup japanese-traditional-chinese.mobi 食べなかった`. Kindling simulates lookup, and the Kindle does its own word selection in an ebook.
