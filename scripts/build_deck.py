#!/usr/bin/env python3
"""Build Japanese Tea Label Kanji Anki deck (.apkg) plus CSV and TSV exports.

Zero external dependencies: uses only the Python 3 standard library.
"""

from __future__ import annotations

import csv
import hashlib
import html
import json
import re
import sqlite3
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DIST_DIR = ROOT / "dist"
SOURCE_JSON = DATA_DIR / "tea-label-kanji.json"
OUT_APKG = DIST_DIR / "japanese-tea-label-kanji.apkg"
OUT_CSV = DATA_DIR / "tea-label-kanji.csv"
OUT_TSV = DATA_DIR / "tea-label-kanji.tsv"

# Deterministic IDs so updating the deck cleanly merges notes in Anki.
MODEL_ID = 1765987200101
DECK_ID = 1765987200202
DECK_NAME = "Japanese Tea Label Kanji"
MODEL_NAME = "Japanese Tea Label Kanji (Prefectures)"
CREATED_SEC = 1765929600  # 2026-12-17T00:00:00Z
MODIFIED_MS = 1765987200000
BASE_NOTE_ID = 1765987210000
BASE_CARD_ID = 1765987220000

FIELD_NAMES = [
    "Kanji",
    "Category",
    "Kana",
    "Romaji",
    "English",
    "Meaning",
    "BuyingTip",
    "Aliases",
    "GuideURL",
]

CARD_CSS = """\
.card {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Hiragino Kaku Gothic ProN", "Noto Sans JP", "Yu Gothic", sans-serif;
  background-color: #f6f4ee;
  color: #1f241f;
  margin: 0;
  padding: 20px 14px;
  line-height: 1.55;
  text-align: center;
}
.tin-card {
  max-width: 540px;
  margin: 0 auto;
  background: #fffdf8;
  border: 1px solid #dfd9c9;
  border-radius: 14px;
  padding: 28px 24px 22px;
  box-shadow: 0 2px 10px rgba(31, 36, 31, 0.05);
  text-align: left;
}
.tin-card.front-face {
  text-align: center;
  padding: 36px 24px 30px;
}
.category-pill {
  display: inline-block;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.09em;
  text-transform: uppercase;
  color: #2f5a3e;
  background: #eaf2ec;
  border: 1px solid #cfe0d3;
  border-radius: 999px;
  padding: 4px 12px;
  margin-bottom: 18px;
}
.kanji-hero {
  font-family: "Hiragino Mincho ProN", "Yu Mincho", "Noto Serif JP", "Hiragino Kaku Gothic ProN", serif;
  font-size: 46px;
  font-weight: 600;
  letter-spacing: 0.04em;
  line-height: 1.25;
  color: #17211a;
  margin: 6px 0 18px;
  word-break: keep-all;
}
.front-rule {
  width: 44px;
  height: 1px;
  background: #d5cfbe;
  margin: 0 auto 14px;
}
.front-prompt {
  font-size: 12px;
  color: #6b7269;
  letter-spacing: 0.03em;
}
.back-header {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 8px;
  border-bottom: 1px solid #e6e0d2;
  padding-bottom: 14px;
  margin-bottom: 16px;
}
.kanji-compact {
  font-family: "Hiragino Mincho ProN", "Yu Mincho", "Noto Serif JP", serif;
  font-size: 30px;
  font-weight: 600;
  color: #17211a;
  line-height: 1.2;
}
.reading-row {
  margin-bottom: 10px;
  font-size: 15px;
  color: #3d5243;
}
.kana {
  font-weight: 600;
  margin-right: 8px;
}
.romaji {
  color: #5d6860;
}
.english-gloss {
  font-size: 20px;
  font-weight: 700;
  color: #17211a;
  margin: 0 0 12px;
  line-height: 1.3;
}
.meaning {
  font-size: 15px;
  color: #2d342e;
  margin: 0 0 16px;
}
.tip-box {
  background: #f3f7f3;
  border-left: 3px solid #2f5a3e;
  border-radius: 6px;
  padding: 12px 14px;
  margin: 0 0 14px;
}
.tip-label {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: #2f5a3e;
  margin-bottom: 4px;
}
.tip-text {
  font-size: 14px;
  color: #243026;
  margin: 0;
}
.aliases {
  font-size: 12.5px;
  color: #646c63;
  margin: 0 0 14px;
}
.aliases strong {
  color: #464f47;
  font-weight: 600;
}
.card-footer {
  border-top: 1px solid #ebe5d8;
  padding-top: 11px;
  margin-top: 6px;
  font-size: 11.5px;
  color: #747c73;
  display: flex;
  flex-wrap: wrap;
  gap: 6px 12px;
  justify-content: space-between;
}
.card-footer a {
  color: #3a6448;
  text-decoration: none;
}
.card-footer a:hover {
  text-decoration: underline;
}
.nightMode.card, .night_mode.card {
  background-color: #171a18;
  color: #e7e9e4;
}
.nightMode .tin-card, .night_mode .tin-card {
  background: #202521;
  border-color: #343d36;
  box-shadow: none;
}
.nightMode .category-pill, .night_mode .category-pill {
  color: #a9d3b4;
  background: #26352a;
  border-color: #395140;
}
.nightMode .kanji-hero, .night_mode .kanji-hero,
.nightMode .kanji-compact, .night_mode .kanji-compact,
.nightMode .english-gloss, .night_mode .english-gloss {
  color: #f3f5f0;
}
.nightMode .front-rule, .night_mode .front-rule {
  background: #3d473f;
}
.nightMode .front-prompt, .night_mode .front-prompt,
.nightMode .romaji, .night_mode .romaji,
.nightMode .aliases, .night_mode .aliases,
.nightMode .card-footer, .night_mode .card-footer {
  color: #a1aba2;
}
.nightMode .back-header, .night_mode .back-header,
.nightMode .card-footer, .night_mode .card-footer {
  border-color: #333b35;
}
.nightMode .reading-row, .night_mode .reading-row {
  color: #b7d7bf;
}
.nightMode .meaning, .night_mode .meaning {
  color: #d7dcd7;
}
.nightMode .tip-box, .night_mode .tip-box {
  background: #253028;
  border-left-color: #6ea87f;
}
.nightMode .tip-label, .night_mode .tip-label {
  color: #9ecfa9;
}
.nightMode .tip-text, .night_mode .tip-text {
  color: #dce3dd;
}
.nightMode .card-footer a, .night_mode .card-footer a {
  color: #8cc49b;
}
"""

FRONT_TEMPLATE = """\
<div class="tin-card front-face">
  <div class="category-pill">{{Category}}</div>
  <div class="kanji-hero" lang="ja">{{Kanji}}</div>
  <div class="front-rule"></div>
  <div class="front-prompt">Decode reading, meaning &amp; buying tip</div>
</div>
"""

BACK_TEMPLATE = """\
<div class="tin-card back-face">
  <div class="back-header">
    <div class="kanji-compact" lang="ja">{{Kanji}}</div>
    <div class="category-pill" style="margin-bottom:0;">{{Category}}</div>
  </div>
  <div class="reading-row">
    <span class="kana" lang="ja">{{Kana}}</span>
    <span class="romaji">· {{Romaji}}</span>
  </div>
  <div class="english-gloss">{{English}}</div>
  <p class="meaning">{{Meaning}}</p>
  <div class="tip-box">
    <div class="tip-label">Supermarket &amp; Label Tip</div>
    <p class="tip-text">{{BuyingTip}}</p>
  </div>
  {{#Aliases}}
  <div class="aliases"><strong>Also printed as:</strong> {{Aliases}}</div>
  {{/Aliases}}
  <div class="card-footer">
    <span>Practice: <a href="https://www.prefecturestea.com/japanese-tea-label-quiz">Tea Label Quiz</a></span>
    <span>Full stamps: <a href="https://www.prefecturestea.com/japanese-tea-label-decoder">Label Decoder</a>{{#GuideURL}} · <a href="{{GuideURL}}">Guide</a>{{/GuideURL}}</span>
  </div>
</div>
"""

HTML_TAG_RE = re.compile(r"<[^>]+>")


def strip_html(text: str) -> str:
    return html.unescape(HTML_TAG_RE.sub("", text)).strip()


def anki_checksum(text: str) -> int:
    digest = hashlib.sha1(strip_html(text).encode("utf-8")).hexdigest()
    return int(digest[:8], 16)


def stable_guid(term_id: str) -> str:
    alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    num = int(hashlib.sha256(f"prefectures-tea-kanji:{term_id}".encode("utf-8")).hexdigest()[:16], 16)
    chars: list[str] = []
    for _ in range(10):
        num, rem = divmod(num, len(alphabet))
        chars.append(alphabet[rem])
    return "".join(chars)


def build_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE col (
            id integer primary key,
            crt integer not null,
            mod integer not null,
            scm integer not null,
            ver integer not null,
            dty integer not null,
            usn integer not null,
            ls integer not null,
            conf text not null,
            models text not null,
            decks text not null,
            dconf text not null,
            tags text not null
        );
        CREATE TABLE notes (
            id integer primary key,
            guid text not null,
            mid integer not null,
            mod integer not null,
            usn integer not null,
            tags text not null,
            flds text not null,
            sfld integer not null,
            csum integer not null,
            flags integer not null,
            data text not null
        );
        CREATE TABLE cards (
            id integer primary key,
            nid integer not null,
            did integer not null,
            ord integer not null,
            mod integer not null,
            usn integer not null,
            type integer not null,
            queue integer not null,
            due integer not null,
            ivl integer not null,
            factor integer not null,
            reps integer not null,
            lapses integer not null,
            left integer not null,
            odue integer not null,
            odid integer not null,
            flags integer not null,
            data text not null
        );
        CREATE TABLE revlog (
            id integer primary key,
            cid integer not null,
            usn integer not null,
            ease integer not null,
            ivl integer not null,
            lastIvl integer not null,
            factor integer not null,
            time integer not null,
            type integer not null
        );
        CREATE TABLE graves (
            usn integer not null,
            oid integer not null,
            type integer not null
        );
        CREATE INDEX ix_notes_usn ON notes (usn);
        CREATE INDEX ix_cards_usn ON cards (usn);
        CREATE INDEX ix_revlog_usn ON revlog (usn);
        CREATE INDEX ix_cards_nid ON cards (nid);
        CREATE INDEX ix_cards_sched ON cards (did, queue, due);
        CREATE INDEX ix_revlog_cid ON revlog (cid);
        CREATE INDEX ix_notes_csum ON notes (csum);
        """
    )


def export_tabular(terms: list[dict]) -> None:
    columns = [
        "id",
        "kanji",
        "kana",
        "romaji",
        "english",
        "category",
        "meaning",
        "buying_tip",
        "aliases",
        "guide_url",
        "tags",
    ]
    for path, delimiter in ((OUT_CSV, ","), (OUT_TSV, "\t")):
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=columns, delimiter=delimiter)
            writer.writeheader()
            for term in terms:
                writer.writerow(
                    {
                        "id": term["id"],
                        "kanji": term["kanji"],
                        "kana": term["kana"],
                        "romaji": term["romaji"],
                        "english": term["english"],
                        "category": term["category"],
                        "meaning": term["meaning"],
                        "buying_tip": term["buying_tip"],
                        "aliases": " | ".join(term.get("aliases", [])),
                        "guide_url": term["guide_url"],
                        "tags": " ".join(term.get("tags", [])),
                    }
                )


def build_apkg(terms: list[dict]) -> None:
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    mod_sec = MODIFIED_MS // 1000

    conf = {
        "activeDecks": [DECK_ID],
        "curDeck": DECK_ID,
        "newSpread": 0,
        "collapseTime": 1200,
        "timeLim": 0,
        "estTimes": True,
        "dueCounts": True,
        "curModel": str(MODEL_ID),
        "nextPos": len(terms) + 1,
        "sortType": "noteFld",
        "sortBackwards": False,
        "addToCur": True,
    }

    fields = [
        {
            "name": name,
            "ord": idx,
            "sticky": False,
            "rtl": False,
            "font": "Hiragino Sans",
            "size": 20,
            "media": [],
        }
        for idx, name in enumerate(FIELD_NAMES)
    ]

    models = {
        str(MODEL_ID): {
            "id": MODEL_ID,
            "name": MODEL_NAME,
            "type": 0,
            "mod": mod_sec,
            "usn": -1,
            "sortf": 0,
            "did": DECK_ID,
            "tmpls": [
                {
                    "name": "Kanji to Meaning",
                    "ord": 0,
                    "qfmt": FRONT_TEMPLATE,
                    "afmt": BACK_TEMPLATE,
                    "bqfmt": "",
                    "bafmt": "",
                    "did": None,
                    "bfont": "",
                    "bsize": 0,
                }
            ],
            "flds": fields,
            "css": CARD_CSS,
            "latexPre": "\\documentclass[12pt]{article}\n\\begin{document}\n",
            "latexPost": "\n\\end{document}",
            "latexsvg": False,
            "req": [[0, "all", [0]]],
            "tags": [],
            "vers": [],
        }
    }

    decks = {
        "1": {
            "id": 1,
            "name": "Default",
            "mod": mod_sec,
            "usn": 0,
            "lrnToday": [0, 0],
            "revToday": [0, 0],
            "newToday": [0, 0],
            "timeToday": [0, 0],
            "collapsed": False,
            "browserCollapsed": False,
            "desc": "",
            "dyn": 0,
            "conf": 1,
            "extendNew": 10,
            "extendRev": 50,
        },
        str(DECK_ID): {
            "id": DECK_ID,
            "name": DECK_NAME,
            "mod": mod_sec,
            "usn": -1,
            "lrnToday": [0, 0],
            "revToday": [0, 0],
            "newToday": [0, 0],
            "timeToday": [0, 0],
            "collapsed": False,
            "browserCollapsed": False,
            "desc": (
                "Decode 91 essential Japanese tea tin & supermarket label terms — tea styles, "
                "harvests, steaming & roasting, regional seals, cultivars, and back-of-pack "
                "date stamps. Practice live at https://www.prefecturestea.com/japanese-tea-label-quiz"
            ),
            "dyn": 0,
            "conf": 1,
            "extendNew": 10,
            "extendRev": 50,
        },
    }

    dconf = {
        "1": {
            "id": 1,
            "name": "Default",
            "mod": 0,
            "usn": 0,
            "maxTaken": 60,
            "autoplay": True,
            "timer": 0,
            "replayq": True,
            "new": {
                "bury": False,
                "delays": [1, 10],
                "initialFactor": 2500,
                "ints": [1, 4, 7],
                "order": 1,
                "perDay": 20,
            },
            "rev": {
                "bury": False,
                "ease4": 1.3,
                "fuzz": 0.05,
                "ivlFct": 1,
                "maxIvl": 36500,
                "minSpace": 1,
                "perDay": 200,
            },
            "lapse": {
                "delays": [10],
                "leechAction": 0,
                "leechFails": 8,
                "minInt": 1,
                "mult": 0,
            },
        }
    }

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "collection.anki2"
        conn = sqlite3.connect(db_path)
        try:
            build_schema(conn)
            conn.execute(
                """
                INSERT INTO col (id, crt, mod, scm, ver, dty, usn, ls, conf, models, decks, dconf, tags)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    1,
                    CREATED_SEC,
                    MODIFIED_MS,
                    MODIFIED_MS,
                    11,
                    0,
                    0,
                    0,
                    json.dumps(conf, ensure_ascii=False),
                    json.dumps(models, ensure_ascii=False),
                    json.dumps(decks, ensure_ascii=False),
                    json.dumps(dconf, ensure_ascii=False),
                    "{}",
                ),
            )

            for idx, term in enumerate(terms):
                note_id = BASE_NOTE_ID + idx
                card_id = BASE_CARD_ID + idx
                aliases_str = " · ".join(term.get("aliases", []))
                field_values = [
                    html.escape(term["kanji"]),
                    html.escape(term["category"]),
                    html.escape(term["kana"]),
                    html.escape(term["romaji"]),
                    html.escape(term["english"]),
                    html.escape(term["meaning"]),
                    html.escape(term["buying_tip"]),
                    html.escape(aliases_str),
                    term["guide_url"],
                ]
                flds = "\x1f".join(field_values)
                sfld = strip_html(field_values[0])
                csum = anki_checksum(sfld)
                tags_list = term.get("tags", [])
                tags_str = f" {' '.join(tags_list)} " if tags_list else ""

                conn.execute(
                    """
                    INSERT INTO notes (id, guid, mid, mod, usn, tags, flds, sfld, csum, flags, data)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        note_id,
                        stable_guid(term["id"]),
                        MODEL_ID,
                        mod_sec,
                        -1,
                        tags_str,
                        flds,
                        sfld,
                        csum,
                        0,
                        "",
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO cards (id, nid, did, ord, mod, usn, type, queue, due, ivl, factor, reps, lapses, left, odue, odid, flags, data)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        card_id,
                        note_id,
                        DECK_ID,
                        0,
                        mod_sec,
                        -1,
                        0,
                        0,
                        idx + 1,
                        0,
                        0,
                        0,
                        0,
                        0,
                        0,
                        0,
                        0,
                        "",
                    ),
                )

            conn.commit()
        finally:
            conn.close()

        with zipfile.ZipFile(OUT_APKG, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(db_path, arcname="collection.anki2")
            zf.writestr("media", "{}")


def main() -> None:
    payload = json.loads(SOURCE_JSON.read_text(encoding="utf-8"))
    terms = payload["terms"]
    if not terms:
        raise SystemExit("No terms found in source JSON.")
    export_tabular(terms)
    build_apkg(terms)
    print(f"Built {OUT_APKG} ({OUT_APKG.stat().st_size:,} bytes) with {len(terms)} cards.")
    print(f"Exported {OUT_CSV} and {OUT_TSV}.")


if __name__ == "__main__":
    main()
