#!/usr/bin/env python3
"""Look up words in the STE dictionary built from the user's copy of ASD-STE100.

  python3 ste_lookup.py utilize perform check
  python3 ste_lookup.py --examples check     # also print the entry text from the source copy

Shows, for each word: approved entries (part of speech, forms, approved meaning, and
"for other meanings use" words) and unapproved entries (part of speech, alternatives).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
DICT = SKILL_DIR / "data" / "dictionary.json"
WORDLIST = SKILL_DIR / "data" / "wordlist.json"


def source_entry(word: str, max_lines: int = 18) -> list[str]:
    """The raw dictionary text for a headword, from the user's copy (if present)."""
    src = next((p for p in (SKILL_DIR / "data").glob("ste_source.*")), None)
    if not src or src.suffix == ".pdf":
        return []
    lines = src.read_text(encoding="utf-8", errors="replace").splitlines()
    start = next((i for i, l in enumerate(lines) if re.search(r"Page 2-1-A1\b", l)), 0)
    pat = re.compile(rf"^{re.escape(word)}\s*\((n|v|adj|adv|pron|art|prep|conj)\)", re.I)
    out = []
    for i in range(start, len(lines)):
        if pat.match(lines[i].strip()) and lines[i].strip()[0].isupper() == word[0].isupper():
            out.append("\n".join(l for l in lines[i:i + max_lines]))
    return out


def base_forms(w: str) -> list[str]:
    c = []
    if w.endswith("ies"): c.append(w[:-3] + "y")
    if w.endswith("es"): c.append(w[:-2])
    if w.endswith("s"): c.append(w[:-1])
    if w.endswith("ied"): c.append(w[:-3] + "y")
    if w.endswith("ed"): c += [w[:-1], w[:-2]]
    if w.endswith("ed") and len(w) > 4 and w[-3] == w[-4]: c.append(w[:-3])
    if w.endswith("ing"): c += [w[:-3], w[:-3] + "e"]
    return c


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("words", nargs="+")
    ap.add_argument("--examples", action="store_true", help="Show the entry text from the source copy")
    a = ap.parse_args(argv)
    from_wordlist = False
    if DICT.exists():
        d = json.loads(DICT.read_text(encoding="utf-8"))
    elif WORDLIST.exists():
        d = json.loads(WORDLIST.read_text(encoding="utf-8"))
        from_wordlist = True
        print("(built-in word list: words, parts of speech and alternatives only — no meanings; "
              "build the dictionary with install.sh --source <your ASD-STE100 copy> for those)")
    else:
        sys.exit("neither data/dictionary.json nor data/wordlist.json found.")
    for w in a.words:
        lw = w.lower()
        hits_a = [e for e in d["approved"] if e["word"].lower() == lw
                  or lw in (f.lower() for f in e.get("forms", []))]
        hits_u = [e for e in d["unapproved"] if e["word"].lower() == lw]
        if not hits_a and not hits_u:  # try base forms: located -> locate, bolts -> bolt
            for c in base_forms(lw):
                hits_a = [e for e in d["approved"] if e["word"].lower() == c]
                hits_u = [e for e in d["unapproved"] if e["word"].lower() == c]
                if hits_a or hits_u:
                    print(f"== {w} (as {c})")
                    break
            else:
                print(f"== {w}")
        else:
            print(f"== {w}")
        if not hits_a and not hits_u:
            print("  not in the dictionary (technical noun/verb, or rewrite with approved words)")
        for e in hits_a:
            forms = f" [{', '.join(e['forms'])}]" if e.get("forms") else ""
            print(f"  APPROVED {e['word']} ({e['pos']}){forms}")
            for m in e.get("meanings", []):
                print(f"    meaning: {m}")
            if e.get("other_meanings_use"):
                print(f"    for other meanings use: {', '.join(e['other_meanings_use'])}")
        for e in hits_u:
            print(f"  not approved: {e['word']} ({e['pos']}) -> {', '.join(e['alternatives'])}")
            if e.get("note"):
                print(f"    note: {e['note']}")
        if a.examples:
            if from_wordlist:
                print("  (--examples needs the source copy: install.sh --source <your ASD-STE100 copy>)")
                continue
            for block in source_entry(w.upper() if hits_a else w) + (source_entry(w) if hits_a and hits_u else []):
                print("  --- source entry ---")
                print("  " + block.replace("\n", "\n  "))
    return 0


if __name__ == "__main__":
    sys.exit(main())
