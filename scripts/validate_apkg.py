#!/usr/bin/env python3
"""Programmatically verify an Anki .apkg archive for import integrity."""

from __future__ import annotations

import hashlib
import html
import json
import re
import sqlite3
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_APKG = Path(__file__).resolve().parent.parent / "dist" / "japanese-tea-label-kanji.apkg"
HTML_TAG_RE = re.compile(r"<[^>]+>")
PLACEHOLDER_RE = re.compile(r"\{\{[#^/]?([A-Za-z0-9_]+)\}\}")


def strip_html(text: str) -> str:
    return html.unescape(HTML_TAG_RE.sub("", text)).strip()


def expected_checksum(text: str) -> int:
    return int(hashlib.sha1(strip_html(text).encode("utf-8")).hexdigest()[:8], 16)


def validate(apkg_path: Path) -> dict:
    if not apkg_path.exists():
        raise AssertionError(f"File not found: {apkg_path}")

    with zipfile.ZipFile(apkg_path, "r") as zf:
        bad = zf.testzip()
        assert bad is None, f"Corrupt ZIP entry: {bad}"
        names = set(zf.namelist())
        assert "collection.anki2" in names, f"Missing collection.anki2 (found: {names})"
        assert "media" in names, f"Missing media manifest (found: {names})"

        media_raw = zf.read("media").decode("utf-8")
        media = json.loads(media_raw)
        assert isinstance(media, dict), "media must be a JSON object"
        assert media == {}, f"Expected empty media object, got {media}"

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "collection.anki2"
            db_path.write_bytes(zf.read("collection.anki2"))

            conn = sqlite3.connect(db_path)
            try:
                integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
                assert integrity == "ok", f"SQLite integrity check failed: {integrity}"

                tables = {
                    row[0]
                    for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
                required_tables = {"col", "notes", "cards", "revlog", "graves"}
                assert required_tables.issubset(tables), f"Missing tables: {required_tables - tables}"

                col_rows = conn.execute(
                    "SELECT ver, conf, models, decks, dconf, tags FROM col"
                ).fetchall()
                assert len(col_rows) == 1, f"Expected 1 col row, got {len(col_rows)}"
                ver, conf_raw, models_raw, decks_raw, dconf_raw, tags_raw = col_rows[0]
                assert ver == 11, f"Expected Anki schema v11, got {ver}"

                conf = json.loads(conf_raw)
                models = json.loads(models_raw)
                decks = json.loads(decks_raw)
                dconf = json.loads(dconf_raw)
                json.loads(tags_raw)

                assert len(models) == 1, f"Expected 1 model, got {len(models)}"
                model_key, model = next(iter(models.items()))
                assert str(model["id"]) == model_key, "Model key/id mismatch"
                field_names = [f["name"] for f in model["flds"]]
                assert len(field_names) == 9, f"Expected 9 fields, got {len(field_names)}"
                assert len(model["tmpls"]) == 1, "Expected 1 card template"
                tmpl = model["tmpls"][0]

                # Verify all Mustache placeholders in qfmt/afmt map to declared fields
                field_set = set(field_names)
                for part_name, tpl in (("qfmt", tmpl["qfmt"]), ("afmt", tmpl["afmt"])):
                    refs = set(PLACEHOLDER_RE.findall(tpl)) - {"FrontSide"}
                    unknown = refs - field_set
                    assert not unknown, f"Unknown field(s) in {part_name}: {unknown}"

                # Verify footer links exist in back template
                assert "https://www.prefecturestea.com/japanese-tea-label-quiz" in tmpl["afmt"]
                assert "https://www.prefecturestea.com/japanese-tea-label-decoder" in tmpl["afmt"]

                # Verify deck exists and matches cards
                assert "1" in decks, "Default deck '1' missing"
                custom_decks = [d for k, d in decks.items() if k != "1"]
                assert len(custom_decks) == 1, f"Expected 1 custom deck, got {len(custom_decks)}"
                deck = custom_decks[0]
                assert "1" in dconf, "Default dconf '1' missing"
                assert conf["curDeck"] == deck["id"], "curDeck does not match custom deck id"

                notes = conn.execute(
                    "SELECT id, guid, mid, tags, flds, sfld, csum FROM notes ORDER BY id"
                ).fetchall()
                cards = conn.execute(
                    "SELECT id, nid, did, ord, due FROM cards ORDER BY due"
                ).fetchall()

                assert len(notes) > 0, "Deck contains zero notes"
                assert len(notes) == len(cards), f"Note/card count mismatch: {len(notes)} vs {len(cards)}"

                seen_guids: set[str] = set()
                seen_sflds: set[str] = set()
                note_ids: set[int] = set()
                categories: dict[str, int] = {}

                for nid, guid, mid, tags, flds, sfld, csum in notes:
                    assert nid not in note_ids, f"Duplicate note id: {nid}"
                    note_ids.add(nid)
                    assert guid and guid not in seen_guids, f"Invalid/duplicate guid: {guid}"
                    seen_guids.add(guid)
                    assert mid == model["id"], f"Note {nid} mid mismatch: {mid}"
                    assert tags.startswith(" ") and tags.endswith(" "), f"Tags not space-padded: {tags!r}"

                    parts = flds.split("\x1f")
                    assert len(parts) == len(field_names), (
                        f"Note {nid} field count {len(parts)} != {len(field_names)}"
                    )
                    kanji, category, kana, romaji, english, meaning, tip, aliases, guide_url = parts
                    for label, val in (
                        ("Kanji", kanji),
                        ("Category", category),
                        ("Kana", kana),
                        ("Romaji", romaji),
                        ("English", english),
                        ("Meaning", meaning),
                        ("BuyingTip", tip),
                    ):
                        assert strip_html(val), f"Note {nid} ({sfld}) has empty {label}"

                    assert guide_url.startswith("https://www.prefecturestea.com/"), (
                        f"Unexpected GuideURL on {nid}: {guide_url}"
                    )
                    assert sfld == strip_html(kanji), f"sfld mismatch on {nid}: {sfld!r}"
                    assert sfld not in seen_sflds, f"Duplicate Kanji card: {sfld}"
                    seen_sflds.add(sfld)
                    assert csum == expected_checksum(sfld), (
                        f"Checksum mismatch on {nid} ({sfld}): {csum} != {expected_checksum(sfld)}"
                    )
                    categories[strip_html(category)] = categories.get(strip_html(category), 0) + 1

                card_nids = set()
                for idx, (cid, nid, did, ord_, due) in enumerate(cards, start=1):
                    assert nid in note_ids, f"Orphan card {cid} -> missing note {nid}"
                    assert nid not in card_nids, f"Duplicate card for note {nid}"
                    card_nids.add(nid)
                    assert did == deck["id"], f"Card {cid} deck mismatch: {did}"
                    assert ord_ == 0, f"Card {cid} unexpected ord: {ord_}"
                    assert due == idx, f"Card {cid} due sequence gap: {due} != {idx}"

                return {
                    "apkg_path": str(apkg_path),
                    "size_bytes": apkg_path.stat().st_size,
                    "zip_entries": sorted(names),
                    "sqlite_integrity": integrity,
                    "schema_version": ver,
                    "deck_name": deck["name"],
                    "deck_id": deck["id"],
                    "model_name": model["name"],
                    "model_id": model["id"],
                    "notes_count": len(notes),
                    "cards_count": len(cards),
                    "fields": field_names,
                    "categories": categories,
                    "checksums_verified": len(notes),
                    "media_manifest": media,
                }
            finally:
                conn.close()


def main() -> None:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_APKG
    report = validate(target)
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
