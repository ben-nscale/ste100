#!/usr/bin/env python3
"""Build data/dictionary.json from the user's own copy of ASD-STE100 (Issue 9 layout).

Input: the ASD-STE100 PDF, or a plain-text extraction of it (.txt).
Output: JSON with "approved" and "unapproved" entries:
  approved:   {"word", "pos", "forms": [...], "meanings": [...], "other_meanings_use": [...]}
  unapproved: {"word", "pos", "alternatives": ["PRECISION (n)", "AT THE SAME TIME", ...]}

The dictionary is ASD's copyright. The built file is for the user's own use with
their own copy of the standard; do not publish or redistribute it.

Usage:
  python3 build_dictionary.py ASD-STE100.pdf --out ../data/dictionary.json
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

POS = r"(?:n|v|adj|adv|pron|art|prep|conj)"
# A definition (column 2 of an approved entry) opens in sentence case.
DEF_RE = re.compile(r"^(\d+\.\s*)?(A\s+[a-z]|An\s+[a-z]|[A-Z][a-z])")


def order_key(word: str) -> str:
    return re.sub(r"[^a-z ]", "", word.lower())
# Headword at the start of a line: WORD (pos) …   word (pos) …   multi-word ones too.
HEAD_RE = re.compile(rf"^([A-Za-z][A-Za-z'\-]*(?: [A-Za-z][A-Za-z'\-]*){{0,3}})\s*\(({POS})\)\s*(.*)$")
# A headword whose "(pos)" wrapped onto the next line.
WRAP_WORD_RE = re.compile(r"^([A-Za-z][A-Za-z'\-]*(?: [A-Za-z][A-Za-z'\-]*){0,3})\s*$")
WRAP_POS_RE = re.compile(rf"^\(({POS})\)\s*(.*)$")
# An approved alternative: UPPERCASE word(s) with a part of speech, TN or TV.
ALT_RE = re.compile(rf"\b([A-Z][A-Z'\-]*(?: [A-Z][A-Z'\-]*){{0,3}}) \(({POS}|TN|TV)\)")
NOISE_RE = re.compile(
    r"^(ASD[- ]STE100 Simplified Technical English|Page \d-\d+-\S+ .*|Issue 9 Part 2.*|"
    r"\d{4}-\d{2}-\d{2}|Blank Page|Word( Approved meaning/)?|\(part of speech\)( ALTERNATIVES.*)?|"
    r"Approved meaning/|ALTERNATIVES|STE EXAMPLE Non-STE example|Word\s*$)\s*$")
FORMS_RE = re.compile(r"^\(?[A-Z][A-Z'\-]*(?:,\s*\(?(?:also )?[A-Z][A-Z'\-]*\)?)*\)?,?\s*$")


def load_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        try:
            return subprocess.run(["pdftotext", str(path), "-"], check=True,
                                  capture_output=True, text=True).stdout
        except (OSError, subprocess.CalledProcessError):
            from pypdf import PdfReader  # type: ignore
            return "\n".join(p.extract_text() or "" for p in PdfReader(str(path)).pages)
    return path.read_text(encoding="utf-8", errors="replace")


def clean_text(text: str) -> str:
    """PDF extraction leaves \x02 where a hyphen was: either a real hyphen ("non-STE",
    "THREE-PHASE") or a line-break hyphenation ("COUNTERCLOCK-WISE"). Join the halves
    when the joined word occurs elsewhere in the text; otherwise restore the hyphen."""
    words = set(re.findall(r"[A-Za-z]{4,}", text.lower()))

    def fix(m: re.Match) -> str:
        left, right = m.group(1), m.group(2)
        return left + right if (left + right).lower() in words else f"{left}-{right}"

    text = re.sub(r"([A-Za-z]+)\x02([A-Za-z]+)", fix, text)
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)


def is_upper(s: str) -> bool:
    letters = [c for c in s if c.isalpha()]
    return bool(letters) and all(c.isupper() for c in letters)


def dictionary_lines(text: str) -> list[str]:
    lines = [l.rstrip() for l in text.splitlines()]
    # Start at the first real entry ("A (art)") after the "Guide to the dictionary".
    # The entries start on dictionary page 2-1-A1; the introduction before it repeats
    # sample entries that must not be counted.
    page1 = next((i for i, l in enumerate(lines) if re.search(r"Page 2-1-A1\b", l)), 0)
    start = next(i for i in range(page1, len(lines)) if re.match(r"^A \(art\)", lines[i].strip()))
    out = []
    for l in lines[start:]:
        s = l.strip()
        pm = re.search(r"Page 2-1-([A-Z])\d", s)
        if pm:
            out.append(f"@@PAGE {pm.group(1)}")
        elif s and not NOISE_RE.match(s):
            out.append(s)
    return out


def classify_head(word: str, rest: str, nxt: str) -> str:
    """Return 'approved', 'unapproved' or 'alt' (an alternative / example line, not a head)."""
    if word.islower():
        return "unapproved"
    if not is_upper(word):
        return "alt"
    # UPPERCASE: an approved headword has forms, a definition or a help line next;
    # an alternative is followed directly by an UPPERCASE STE example.
    if rest.startswith(",") or rest.startswith("("):
        return "approved"
    if rest:
        # A definition opens in sentence case ("To change…", "1. To…", "Function word:");
        # an STE example opens in UPPERCASE; help text continues mid-sentence.
        return "approved" if DEF_RE.match(rest) else "alt"
    if FORMS_RE.match(nxt) or nxt.startswith("No other") or nxt.startswith("(also"):
        return "approved"
    return "approved" if DEF_RE.match(nxt) else "alt"


def phrase_alternative(first: str, after: list[str]) -> str:
    """Column 2 (the phrase) and column 3 (the STE example) merge in the text. The example
    uses the phrase, so the phrase is the longest opening run of words (max 5) that occurs
    again in the text that follows."""
    toks = first.split()
    rest = " ".join(toks) + " " + " ".join(l for l in after[:8] if is_upper(l))
    for k in range(min(5, len(toks)), 0, -1):
        cand = " ".join(toks[:k])
        if rest.count(cand) >= 2:
            return cand
    return " ".join(toks[:3])


def detect(lines: list[str], i: int):
    """Head-like line at i: (word, pos, rest, lines_used, next_line) or None."""
    line = lines[i]
    nxt = lines[i + 1] if i + 1 < len(lines) else ""
    m = HEAD_RE.match(line)
    if not m and WRAP_WORD_RE.match(line) and WRAP_POS_RE.match(nxt):
        pm = WRAP_POS_RE.match(nxt)
        return line.strip(), pm.group(1), pm.group(2).strip(), 2, (lines[i + 2] if i + 2 < len(lines) else "")
    if m:
        return m.group(1), m.group(2), m.group(3).strip(), 1, nxt
    return None


def select_heads(lines: list[str]) -> dict:
    """Pick the real headwords. Every line that looks like one is a candidate; the
    dictionary is alphabetical, so the true headwords are the longest non-decreasing
    run of candidates (per page letter). Stray lines (alternatives followed by help
    text, words quoted in examples) fall out of that run."""
    import bisect
    cands = []  # (index, kind, word, key)
    page = "A"
    for i, line in enumerate(lines):
        if line.startswith("@@PAGE "):
            page = line[-1]
            continue
        det = detect(lines, i)
        if not det:
            continue
        word, pos, rest, _, nxt = det
        kind = classify_head(word, rest, nxt)
        if kind == "unapproved" and not re.match(r"^[a-z]", word):
            kind = "alt"
        if kind == "alt":
            continue
        options = [word]
        prev = lines[i - 1] if i else ""
        # A headword can wrap over two lines ("DOWNSTREAM" / "OF (prep)").
        if re.match(r"^[A-Za-z][A-Za-z'\-]*$", prev) and prev.isupper() == word.isupper():
            options.append(f"{prev} {word}")
        for w in options:
            k = order_key(w)
            if k[:1].upper() == page:
                cands.append((i, kind, w, f"{page}|{k}"))
    # Longest non-decreasing subsequence over keys (two options per index → keep
    # at most one per index by preferring the plain word, ties broken by position).
    keys = [c[3] for c in cands]
    tails, tails_idx, parent = [], [], [-1] * len(cands)
    for j, k in enumerate(keys):
        pos = bisect.bisect_right(tails, k)
        # do not chain two options of the same line
        while pos > 0 and cands[tails_idx[pos - 1]][0] == cands[j][0]:
            pos -= 1
        parent[j] = tails_idx[pos - 1] if pos > 0 else -1
        if pos == len(tails):
            tails.append(k); tails_idx.append(j)
        elif k < tails[pos]:
            tails[pos] = k; tails_idx[pos] = j
    chosen = {}
    j = tails_idx[-1] if tails_idx else -1
    while j != -1:
        i, kind, w, _ = cands[j]
        chosen.setdefault(i, (kind, w))
        j = parent[j]
    return chosen


def parse(lines: list[str]) -> dict:
    approved, unapproved = [], []
    cur = None
    heads = select_heads(lines)
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("@@PAGE "):
            i += 1
            continue
        det = detect(lines, i)
        nxt = det[4] if det else (lines[i + 1] if i + 1 < len(lines) else "")
        m_word = None
        if det:
            m_word, m_pos, m_rest, skip, nxt = det
            if i in heads:
                kind = heads[i][0]
                m_word = heads[i][1]
            else:
                kind = "alt"
            if kind in ("approved", "unapproved"):
                cur = {"word": m_word, "pos": m_pos}
                if kind == "approved":
                    cur.update(forms=[], meanings=[], other_meanings_use=[], _in_forms=True)
                    approved.append(cur)
                    # forms may start on the same line: "ADAPT (v), ADAPTS,"
                    cur["forms"] += re.findall(r"[A-Z][A-Z'\-]+", m_rest.split("No other")[0]) if m_rest.startswith(",") else []
                    if m_rest and not m_rest.startswith(",") and not m_rest.startswith("("):
                        cur["meanings"].append(m_rest)
                        cur["_in_forms"] = False
                        cur["_mopen"] = True
                    elif m_rest.startswith("("):  # adjective comparatives on same line
                        cur["forms"] += re.findall(r"[A-Z][A-Z'\-]+", m_rest)
                else:
                    cur.update(alternatives=[])
                    unapproved.append(cur)
                    alts = ALT_RE.findall(m_rest)
                    if alts:
                        cur["alternatives"] += [f"{w} ({p})" for w, p in alts]
                    elif not m_rest and is_upper(nxt):
                        cur["_phrase"] = nxt
                    elif m_rest:
                        # phrase alternative ("AT THE SAME TIME") — uppercase run before the example
                        cur["_phrase"] = m_rest
                i += skip
                continue
            # an alternative line inside an unapproved entry ("HOLD (v) TURN THE …")
            if cur is not None and "alternatives" in cur:
                cur["alternatives"].append(f"{m_word} ({m_pos})")
            elif cur is not None and "forms" in cur and cur.get("_other"):
                cur["other_meanings_use"].append(f"{m_word} ({m_pos})")
            i += skip
            continue

        if cur is not None and "alternatives" in cur:
            cur.setdefault("_after", []).append(line)
        if cur is not None and "forms" in cur:
            if cur.get("_in_forms") and (FORMS_RE.match(line) or line.startswith("(also")):
                cur["forms"] += [w for w in re.findall(r"[A-Z][A-Z'\-]+", line) if w != "ALSO"]
            elif line.startswith("No other"):
                cur["_in_forms"] = False
            elif re.match(r"^For other\s*$|^For other meanings", line):
                cur["_other"] = True
            elif re.match(r"^\d+\.\s", line) and DEF_RE.match(line):
                cur["_in_forms"] = False
                cur["meanings"].append(line)
                cur["_mopen"] = True
            elif not is_upper(line) and not cur["meanings"]:
                cur["_in_forms"] = False
                cur["meanings"].append(line)
                cur["_mopen"] = True
            elif cur.get("_mopen") and re.match(r"^[a-z(]", line):
                cur["meanings"][-1] += " " + line
            else:
                cur["_mopen"] = False
        i += 1

    # Resolve phrase alternatives: keep the leading run of UPPERCASE words that is not the
    # STE example. The PDF columns are merged in text, so take the text up to the first
    # imperative-looking example word only when no (pos) alternative was found.
    for e in unapproved:
        p = e.pop("_phrase", None)
        after = e.pop("_after", [])
        if not e["alternatives"] and p:
            if is_upper(p):
                e["alternatives"].append(phrase_alternative(p, after))
            else:
                # Help text such as "None or a different sentence construction"
                e["note"] = " ".join([p] + [l for l in after[:2] if not is_upper(l)])
                e["alternatives"].append("(use a different sentence construction)")
        e["alternatives"] = list(dict.fromkeys(e["alternatives"]))
    for e in approved:
        for k in ("_in_forms", "_other", "_mopen"):
            e.pop(k, None)
        e["forms"] = list(dict.fromkeys(f for f in e["forms"] if f != e["word"]))
        # Column 2 (meaning) and column 3 (STE example) merge in the text: cut the meaning
        # where a run of UPPERCASE words (the example) starts.
        e["meanings"] = [re.sub(r"\s*(\(\d+\)\s*)?\b[A-Z][A-Z'\-]*(?:\s+[A-Z][A-Z'\-]*)+\b.*$", "", m).strip()
                         for m in e["meanings"]]
        e["meanings"] = [m for m in e["meanings"] if m]
    return {"approved": approved, "unapproved": unapproved}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", help="ASD-STE100 PDF or a .txt extraction of it")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "data" / "dictionary.json"))
    ap.add_argument("--save-text", metavar="PATH",
                    help="Also save the cleaned text of the standard (used by ste_lookup.py --examples)")
    a = ap.parse_args(argv)

    text = clean_text(load_text(Path(a.source))).replace("\r\n", "\n")
    if "Page 2-1-A1" not in text:
        sys.exit("This does not look like ASD-STE100 Issue 9 (dictionary page 2-1-A1 not found). "
                 "If the PDF gives no text, export it to .txt and try again.")
    if a.save_text:
        Path(a.save_text).parent.mkdir(parents=True, exist_ok=True)
        Path(a.save_text).write_text(text, encoding="utf-8")
    data = parse(dictionary_lines(text))
    words_a = {e["word"].lower() for e in data["approved"]}
    words_u = {e["word"].lower() for e in data["unapproved"]}
    data["meta"] = {"source": Path(a.source).name, "issue": "9",
                    "note": "Built from the user's own copy of ASD-STE100. ASD copyright. Do not redistribute."}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"approved entries: {len(data['approved'])} ({len(words_a)} distinct words)")
    print(f"unapproved entries: {len(data['unapproved'])} ({len(words_u)} distinct words)")
    print("Issue 9 states 875 approved and 1274 unapproved words.")
    no_alt = [e["word"] for e in data["unapproved"] if not e["alternatives"]]
    if no_alt:
        print(f"unapproved words with no alternative parsed: {len(no_alt)} e.g. {no_alt[:10]}")
    print(f"written to {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
