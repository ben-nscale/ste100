#!/usr/bin/env python3
"""ASD-STE100 Simplified Technical English checker.

Runs the mechanical checks for a review: sentence and paragraph length, passive voice,
complex tenses, -ing forms, possible noun clusters, contractions, semicolons, vague
wording, safety-instruction structure and (if data/dictionary.json exists) approved /
unapproved words. Output is a list of *candidate* findings for a human or Claude to
confirm; heuristics will produce some false positives.

Usage:
  python3 ste_check.py --input doc.docx [--format md|json] [--type auto|procedural|descriptive]
  echo "Remove the cover." | python3 ste_check.py --input - --format md
"""
from __future__ import annotations

import argparse
import html
import json
import re
import subprocess
import sys
import zipfile
from dataclasses import dataclass, field, asdict
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DICT = SKILL_DIR / "data" / "dictionary.json"
DEFAULT_TERMS = SKILL_DIR / "data" / "terms.txt"

# --------------------------------------------------------------------------- word lists
DETERMINERS = set("""a an the this that these those each every all some any no one two
three four five six seven eight nine ten its their his her your our my either neither
both another other such""".split())
PREPOSITIONS = set("""about above across after against along around at before behind below
beneath beside between by down during for from in inside into near of off on onto out
outside over through to toward towards under until up with within without""".split())
CONJ = set("and or but if then than when while because so as nor until unless".split())
PRONOUNS = set("i you he she it we they them him us me it's itself themselves who which what".split())
AUX = set("""am is are was were be been being has have had do does did will would shall
should can could may might must""".split())
STOP = DETERMINERS | PREPOSITIONS | CONJ | PRONOUNS | AUX | {"not", "to", "also", "only"}

# Common command verbs in technical procedures (used to detect imperatives when the
# dictionary is not available). The dictionary, when present, extends this.
COMMAND_VERBS = set("""adjust align apply attach bend clean close compare connect cut
disconnect do drain examine fill find get give hold increase install keep let lift
loosen lower make measure move open operate prepare pull push put read record release
remove repair replace report set start stop tighten turn use wait wipe write lubricate
inspect check verify ensure perform carry select click press enter type disengage
engage lock unlock monitor discard cover clear calibrate fasten insert lift identify
mark position refer see test torque safety-wire add allow assemble bleed bond charge clamp
collect compress crimp deactivate de-energize disassemble drill energize extend flush grease
inflate isolate label mount note obey place plug polish pour pressurize refill refit reinstall
reset restart retighten retract rotate sand screw seal secure shake shut slide solder spray
stir store switch tag tape unplug unscrew wash fit stop""".split())

# Other common verbs in descriptive text; used only to break noun-cluster runs.
OTHER_VERBS = set("""show supply contain flow decrease prevent cause occur become stay go
come help include receive send control change provide drive move go flow pump pass
contain indicate cool heat rotate supply let point fit""".split()) | COMMAND_VERBS


def is_verb_form(w: str) -> bool:
    w = w.lower()
    return (w in OTHER_VERBS or (w.endswith("es") and w[:-2] in OTHER_VERBS)
            or (w.endswith("s") and w[:-1] in OTHER_VERBS)
            or (w.endswith("ies") and w[:-3] + "y" in OTHER_VERBS))


IRREGULAR_PARTICIPLES = set("""been begun bent bitten blown broken brought built burnt
bought caught chosen come cut dealt done drawn driven eaten fallen felt fed fought found
flown forgotten frozen given gone ground grown hung held hidden hit hurt kept known laid
led left lent let lain lit lost made meant met paid put read rung risen run said seen
sought sold sent set shaken shed shone shot shown shrunk shut sung sunk sat slept slid
spoken spent spun split spread stood stolen stuck struck sworn swept swung taken taught
torn told thought thrown understood woken worn won wound written""".split())

ING_EXCEPTIONS = set("""thing things nothing something anything everything during string
strings spring springs ring rings bring king ceiling ceilings sing wing wings sling slings
swing evening morning housing housings bearing bearings fitting fittings coupling couplings
casing casings opening openings tubing wiring piping lining linings coating coatings
shielding packing rating ratings bushing bushings fairing fairings grating gratings
drawing drawings marking markings reading readings setting settings spacing railing
flooring decking clothing awning""".split())

CONTRACTION_RE = re.compile(r"\b\w+(?:n't|'re|'ve|'ll|'d|'m)\b|\b(?:it|that|there|what|he|she)'s\b", re.I)
VAGUE = ["as required", "as necessary", "as needed", "if necessary", "if required",
         "properly", "correctly", "appropriate", "appropriately", "adequate", "adequately",
         "sufficient", "sufficiently", "suitable", "and so on"]
BRITISH = {"colour": "color", "behaviour": "behavior", "centre": "center", "metre": "meter",
           "litre": "liter", "aluminium": "aluminum", "tyre": "tire", "grey": "gray",
           "labelled": "labeled", "travelled": "traveled", "fibre": "fiber",
           "programme": "program", "favour": "favor", "analyse": "analyze",
           "organise": "organize", "minimise": "minimize", "recognise": "recognize"}

BRITISH_ISE = set("""pressurise depressurise minimise maximise organise recognise
normalise initialise synchronise stabilise authorise energise neutralise optimise
standardise utilise finalise customise sanitise characterise realise summarise
prioritise categorise centralise immobilise magnetise demagnetise polarise vaporise
atomise localise visualise""".split())

ABBREV = {"e.g", "i.e", "etc", "fig", "figs", "no", "nos", "approx", "ref", "para",
          "vol", "max", "min", "mr", "mrs", "dr", "st", "vs", "cf", "par", "sect"}

BE_FORMS_ING = {"is", "are", "was", "were", "be", "been", "am"}

LIST_RE = re.compile(r"^\s*(?:\(?\d{1,3}(?:\.\d{1,3})*[.)]|\(?[a-z][.)]|[-*•·▪])\s+")
LABEL_RE = re.compile(r"^\s*(WARNING|CAUTION|NOTE)\b\s*[:\-–]?\s*", re.I)
HEADING_RE = re.compile(r"^\s*#{1,6}\s+")


# --------------------------------------------------------------------------- data types
@dataclass
class Block:
    id: int
    kind: str              # paragraph | list_item | warning | caution | note | heading
    text: str
    type: str = ""         # procedural | descriptive | safety | heading
    in_proc_list: bool = False
    sentences: list = field(default_factory=list)


@dataclass
class Finding:
    block: int
    sentence: int | None
    severity: str          # High | Medium | Low
    rule: str
    issue: str
    excerpt: str
    suggestion: str = ""


# --------------------------------------------------------------------------- input
def read_input(path: str) -> list[tuple[str, str]]:
    """Return a list of (kind, text) raw blocks."""
    if path == "-":
        return split_plain(sys.stdin.read())
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".docx":
        return read_docx(p)
    if ext == ".pdf":
        return split_plain(read_pdf(p))
    raw = p.read_text(encoding="utf-8", errors="replace")
    if ext in (".html", ".htm"):
        raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
        raw = re.sub(r"(?i)<\s*(br|/p|/li|/h\d|/div|/tr)\s*/?>", "\n\n", raw)
        raw = re.sub(r"(?i)<li[^>]*>", "\n- ", raw)
        raw = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    return split_plain(raw)


def read_pdf(p: Path) -> str:
    try:
        return subprocess.run(["pdftotext", "-layout", str(p), "-"], check=True,
                              capture_output=True, text=True).stdout
    except (OSError, subprocess.CalledProcessError):
        try:
            from pypdf import PdfReader  # type: ignore
        except ImportError:
            sys.exit("Cannot read PDF: install poppler (pdftotext) or `pip install pypdf`.")
        return "\n\n".join(page.extract_text() or "" for page in PdfReader(str(p)).pages)


def read_docx(p: Path) -> list[tuple[str, str]]:
    """Paragraphs from word/document.xml; numbered/bulleted paragraphs become list items."""
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    import xml.etree.ElementTree as ET
    with zipfile.ZipFile(p) as z:
        root = ET.fromstring(z.read("word/document.xml"))
        numbering = ET.fromstring(z.read("word/numbering.xml")) if "word/numbering.xml" in z.namelist() else None
        styles = ET.fromstring(z.read("word/styles.xml")) if "word/styles.xml" in z.namelist() else None
    # numId -> is it a bulleted list? (numbered lists are procedure steps)
    bullet_num: dict[str, bool] = {}
    if numbering is not None:
        abstract = {}
        for an in numbering.iter(f"{ns}abstractNum"):
            lvl = an.find(f"{ns}lvl")
            fmt = lvl.find(f"{ns}numFmt") if lvl is not None else None
            abstract[an.get(f"{ns}abstractNumId")] = (fmt is not None and fmt.get(f"{ns}val") == "bullet")
        for num in numbering.iter(f"{ns}num"):
            ref = num.find(f"{ns}abstractNumId")
            if ref is not None:
                bullet_num[num.get(f"{ns}numId")] = abstract.get(ref.get(f"{ns}val"), True)
    # paragraph style -> numId (styles such as "List Number" carry their own numbering)
    style_num: dict[str, str] = {}
    if styles is not None:
        for st in styles.iter(f"{ns}style"):
            nid = st.find(f"{ns}pPr/{ns}numPr/{ns}numId")
            if nid is not None:
                style_num[(st.get(f"{ns}styleId") or "").lower()] = nid.get(f"{ns}val")
    out = []
    for para in root.iter(f"{ns}p"):
        text = "".join(t.text or "" for t in para.iter(f"{ns}t")).strip()
        if not text:
            continue
        ppr = para.find(f"{ns}pPr")
        style = ""
        is_list = False
        num_id = None
        if ppr is not None:
            ps = ppr.find(f"{ns}pStyle")
            style = (ps.get(f"{ns}val") or "").lower() if ps is not None else ""
            nid = ppr.find(f"{ns}numPr/{ns}numId")
            num_id = nid.get(f"{ns}val") if nid is not None else style_num.get(style)
            is_list = num_id is not None or "list" in style
        if style.startswith("heading") or style == "title":
            out.append(("heading", text))
        elif is_list:
            numbered = (not bullet_num.get(num_id, True)) if num_id else ("number" in style)
            out.append(("step" if numbered else "list_item", text))
        else:
            out.extend(split_plain(text))
    return out


def split_plain(raw: str) -> list[tuple[str, str]]:
    blocks: list[tuple[str, str]] = []
    for chunk in re.split(r"\n\s*\n", raw.replace("\r\n", "\n")):
        lines = [l.rstrip() for l in chunk.split("\n") if l.strip()]
        if not lines:
            continue
        cur: list[str] = []
        cur_kind = "paragraph"

        def flush():
            if cur:
                blocks.append((cur_kind, " ".join(s.strip() for s in cur)))

        for line in lines:
            if HEADING_RE.match(line):
                flush(); cur, cur_kind = [], "paragraph"
                blocks.append(("heading", HEADING_RE.sub("", line).strip()))
            elif LIST_RE.match(line):
                flush()
                numbered = bool(re.match(r"^\s*\(?(\d|[a-z][.)])", line))
                cur, cur_kind = [LIST_RE.sub("", line)], ("step" if numbered else "list_item")
            else:
                cur.append(line)
        flush()
    # A lone short line without end punctuation followed by more text is a heading.
    fixed = []
    for i, (k, t) in enumerate(blocks):
        if (k == "paragraph" and len(t.split()) <= 8 and not re.search(r"[.!?:]$", t)
                and not LABEL_RE.match(t) and i + 1 < len(blocks)):
            fixed.append(("heading", t))
        else:
            fixed.append((k, t))
    return fixed


# --------------------------------------------------------------------------- dictionary
def load_dictionary(path: Path) -> "Dictionary":
    """Load dictionary.json (user-built, full) or wordlist.json (committed, words
    and alternatives only) — the fallback that keeps word checks working on an
    install with no PDF."""
    if path.exists():
        return Dictionary(path)
    fallback = path.parent / "wordlist.json"
    if fallback.exists():
        d = Dictionary(fallback)
        d.source = "wordlist"
        return d
    return Dictionary(path)  # missing: reports "not loaded"


class Dictionary:
    def __init__(self, path: Path | None):
        self.loaded = False
        self.source = "dictionary"  # "dictionary" (user-built) or "wordlist" (committed fallback)
        self.approved: dict[str, dict] = {}   # form -> {"lemma", "pos": [...]}
        self.unapproved: dict[str, dict] = {}  # form -> {"lemma", "alternatives": [...], "pos": [...]}
        self.phrases: list = []
        self.phrase_verbs: set = set()
        if path and path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            for e in data.get("approved", []):
                for form in {e["word"].lower(), *[f.lower() for f in e.get("forms", [])]}:
                    entry = self.approved.setdefault(form, {"lemma": e["word"].lower(), "pos": []})
                    if e.get("pos") and e["pos"] not in entry["pos"]:
                        entry["pos"].append(e["pos"])
            for e in data.get("unapproved", []):
                for form in {e["word"].lower(), *[f.lower() for f in e.get("forms", [])]}:
                    entry = self.unapproved.setdefault(form, {"lemma": e["word"].lower(), "alternatives": [], "pos": []})
                    if e.get("pos") and e["pos"] not in entry["pos"]:
                        entry["pos"].append(e["pos"])
                    for alt in e.get("alternatives", []):
                        if alt not in entry["alternatives"]:
                            entry["alternatives"].append(alt)
            self.loaded = True
        # multi-word unapproved entries ("carry out", "shut down") as inflection-tolerant regexes
        self.phrases = []
        self.phrase_verbs: set[str] = set()
        for e in data.get("unapproved", []) if self.loaded else []:
            w = e["word"].lower()
            if " " in w:
                first, rest = w.split(" ", 1)
                if e.get("pos") == "v":
                    self.phrase_verbs.add(first)
                stem = first[:-1] if first.endswith("e") and len(first) > 3 else first
                rest_pat = r"\s+".join(re.escape(part) for part in rest.split())
                pat = re.compile(r"\b" + re.escape(stem) + r"\w{0,4}\s+" + rest_pat + r"\b", re.I)
                self.phrases.append((pat, e.get("alternatives", [])))
        if not self.loaded:
            self.phrases = []

    @staticmethod
    def candidates(word: str) -> list[str]:
        w = word.lower()
        c = [w]
        if w.endswith("ies") and len(w) > 4: c.append(w[:-3] + "y")
        if w.endswith("es") and len(w) > 3: c.append(w[:-2])
        if w.endswith("s") and len(w) > 3: c.append(w[:-1])
        if w.endswith("ied") and len(w) > 4: c.append(w[:-3] + "y")
        if w.endswith("ed") and len(w) > 3: c += [w[:-2], w[:-1]]
        if len(w) > 4 and w.endswith("ed") and w[-3] == w[-4]: c.append(w[:-3])
        return c

    def lookup_approved(self, word: str):
        for c in self.candidates(word):
            if c in self.approved:
                return self.approved[c]
        return None

    def lookup_unapproved(self, word: str):
        # Exact form first: an approved form must not be shadowed by a stemmed unapproved one.
        w = word.lower()
        if w in self.unapproved and not (w in self.approved):
            return self.unapproved[w]
        if self.lookup_approved(word):
            return None
        for c in self.candidates(word)[1:]:
            if c in self.unapproved:
                return self.unapproved[c]
        return None

    def is_verb(self, word: str) -> bool:
        e = self.lookup_approved(word)
        return bool(e and any(p.startswith("v") for p in e["pos"]))

    def is_any_verb(self, word: str) -> bool:
        """Approved or unapproved verb (used to recognise commands)."""
        if self.is_verb(word) or word.lower() in self.phrase_verbs:
            return True
        u = self.unapproved.get(word.lower())
        return bool(u and "v" in u["pos"])

    def pos_conflict(self, word: str):
        """Word approved as one part of speech and listed as unapproved as another."""
        w = word.lower()
        if w in self.approved and w in self.unapproved:
            return self.approved[w]["pos"], self.unapproved[w]
        return None


# --------------------------------------------------------------------------- text helpers
def split_sentences(text: str) -> list[str]:
    protected = text
    for ab in ABBREV:
        protected = re.sub(rf"\b({re.escape(ab)})\.", lambda m: m.group(1) + "\u2024", protected, flags=re.I)
    protected = re.sub(r"(\d)\.(\d)", "\\1\u2024\\2", protected)
    # A new sentence can also open with a backtick (a code span in markdown text).
    parts = re.split(r"(?<=[.!?])\s+(?=[\"'(\[`]?[A-Z0-9`])", protected.strip())
    return [p.replace("\u2024", ".").strip() for p in parts if p.strip()]


TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'’/.\-]*[A-Za-z0-9]|[A-Za-z0-9]")
UNIT_RE = re.compile(r"^(mm|cm|m|km|in|ft|kg|g|lb|lbs|n|nm|n·m|psi|kpa|mpa|bar|v|a|ma|w|kw|"
                     r"hz|khz|mhz|°c|°f|c|f|s|min|h|ms|l|ml|%|rpm)$", re.I)


def words(sentence: str) -> list[str]:
    return TOKEN_RE.findall(sentence)


def count_words(sentence: str) -> int:
    """Word count per Rules 8.5–8.7: text in parentheses = 1, quoted text = 1, a hyphenated
    word = 1, a number with its unit = 1, an identifier or abbreviation = 1."""
    sentence = re.sub(r"\([^()]*\)", " PAREN ", sentence)
    sentence = re.sub(r"[\"“][^\"”]+[\"”]", " QUOTED ", sentence)
    sentence = re.sub(r"`[^`]+`", " CODE ", sentence)  # a code span = 1 word (identifier)
    toks = words(sentence)
    n, i = 0, 0
    while i < len(toks):
        if re.match(r"^\d", toks[i]) and i + 1 < len(toks) and UNIT_RE.match(toks[i + 1]):
            i += 2
        else:
            i += 1
        n += 1
    return n


def first_word(sentence: str) -> str:
    w = words(sentence)
    return w[0].lower() if w else ""


def is_imperative(sentence: str, d: Dictionary) -> bool:
    s = LABEL_RE.sub("", sentence).strip()
    # "If ..., do X." / "Before you X, do Y." → look after the first comma
    m = re.match(r"^(if|when|before|after|while|until|as soon as)\b[^,]*,\s*(.*)$", s, re.I)
    if m:
        s = m.group(2)
    s = re.sub(r"^\s*(always|never|carefully|slowly|then|again|also)\s+", "", s, flags=re.I)
    if re.match(r"^\s*(do not|don[’']t|never)\b", sentence.strip(), re.I) or \
            re.match(r"^\s*(do not|don[’']t)\b", s, re.I):
        return True
    fw = first_word(s)
    if fw in ("do", "make") and re.match(r"^\s*(do|make)\s+(not|sure)\b", s, re.I):
        return True
    if fw in COMMAND_VERBS:
        return True
    return d.loaded and d.is_any_verb(fw) and fw not in STOP


# --------------------------------------------------------------------------- checks
def classify(block: Block, forced: str, d: Dictionary) -> str:
    if block.kind == "heading":
        return "heading"
    if block.kind in ("warning", "caution"):
        return "safety"
    if forced in ("procedural", "descriptive"):
        return forced
    sents = split_sentences(block.text)
    if block.kind in ("list_item", "step") and (block.in_proc_list or (sents and is_imperative(sents[0], d))):
        return "procedural"
    imper = sum(is_imperative(s, d) for s in sents)
    return "procedural" if sents and imper / len(sents) >= 0.5 else "descriptive"


def check_sentence(b: Block, n: int, s: str, d: Dictionary, terms: set[str],
                   limits: dict, out: list[Finding]) -> None:
    def add(sev, rule, issue, excerpt="", suggestion=""):
        out.append(Finding(b.id, n, sev, rule, issue, excerpt or s[:120], suggestion))

    lower = s.lower()
    wc = count_words(s)
    limit = limits["desc"] if b.type == "descriptive" else limits["proc"]
    if wc > limit:
        add("Medium", "Rule 5.1/6.3 (sentence length)",
            f"{wc} words; the limit for {b.type} text is {limit}.",
            suggestion="Split into shorter sentences, one topic or instruction each.")

    # passive voice
    for m in re.finditer(r"\b(am|is|are|was|were|be|been|being)\s+(?:\w+ly\s+)?(\w+)\b", s, re.I):
        part = m.group(2).lower()
        if (part.endswith("ed") and part not in ("need", "red", "bed", "shed")) or part in IRREGULAR_PARTICIPLES:
            sev = "Medium" if b.type in ("procedural", "safety") else "Low"
            add(sev, "Rule 3.6 (active voice)",
                "Possible passive voice" + (" (check: may be a participle used as an adjective)" if b.type == "descriptive" else "") + ".",
                m.group(0), "Rewrite in the active voice with a clear actor or a command.")

    # complex tenses
    for m in re.finditer(r"\b(has|have|had)\s+(?:not\s+)?(?:\w+ly\s+)?(\w+)\b", s, re.I):
        part = m.group(2).lower()
        if part.endswith("ed") or part in IRREGULAR_PARTICIPLES:
            add("Medium", "Rule 3.4 (complex verb forms)", "Perfect tense (have/has/had + past participle) is not an approved verb form.",
                m.group(0), "Use simple present or simple past.")
    for m in re.finditer(r"\b(would|could|should|might|must|will)\s+have\s+\w+", s, re.I):
        add("Medium", "Rule 3.4 (complex verb forms)", "Complex verb form.", m.group(0), "Use an approved simple tense.")

    # -ing forms: verb use ("before removing the panel") vs. modifier in a technical noun
    # ("landing gear", "cleaning agent")
    wl = words(s)
    for i, w in enumerate(wl):
        lw = w.lower()
        if lw.endswith("ing") and len(lw) > 4 and lw not in ING_EXCEPTIONS and lw not in terms \
                and lw.split("-")[-1] not in ING_EXCEPTIONS:
            if d.loaded and lw in d.approved:
                continue
            prev = wl[i - 1].lower() if i else ""
            nxt = wl[i + 1].lower() if i + 1 < len(wl) else ""
            verb_use = prev not in DETERMINERS and (
                nxt in DETERMINERS or nxt in PRONOUNS or prev in PREPOSITIONS or prev in CONJ
                or prev in BE_FORMS_ING or i == 0 or (not nxt and prev in VERB_TRIGGERS))
            if verb_use:
                add("Medium", "Rule 3.5 (-ing forms)", f"'-ing' form '{w}' used as a verb.", w,
                    "Use a different construction (e.g. 'before you remove', 'when you install').")
            else:
                add("Low", "Rule 3.5 (-ing forms)",
                    f"'{w}' — permitted only as part of a technical noun (e.g. 'landing gear'). Confirm.", w,
                    "If it is not a technical noun, rewrite without the -ing form.")

    # contractions, semicolons
    for m in CONTRACTION_RE.finditer(s):
        add("Low", "Rule 4.2 (contractions)", "Contraction.", m.group(0), "Write the full form.")
    if ";" in s:
        add("Low", "Rule 8.1 (semicolon)", "Semicolon used.", s[:120], "Use two sentences or a vertical list.")

    # vague wording
    for v in VAGUE:
        if re.search(rf"\b{re.escape(v)}\b", lower):
            add("Low", "Rule 4.1 / 9.2 (be specific)", f"Vague expression '{v}'.", v,
                "Give the specific value, condition or reference.")

    # British spelling
    for w in words(s):
        if w.lower() in BRITISH:
            add("Low", "Rule 1.14 (spelling)", "British spelling; STE uses American English.", w,
                BRITISH[w.lower()])

    for w in words(s):
        m = re.match(r"^(\w+?)is(e|es|ed|ing|ation|ations)$", w.lower())
        if m and m.group(1) + "ise" in BRITISH_ISE:
            add("Low", "Rule 1.14 (spelling)", "British spelling; STE uses American English.", w,
                w.lower().replace("is" + m.group(2), "iz" + m.group(2), 1))

    # GR-1: keep "that" after "make sure"
    for m in re.finditer(r"\bmake sure\s+(?!that\b|you\b(?=\s+(?:do|have)\b))(\w+)", s, re.I):
        add("Low", "GR-1 (conjunction 'that')", "\"Make sure\" without \"that\".", m.group(0),
            "Make sure that …")
    # GR-6: Latin abbreviations
    for m in re.finditer(r"\b(e\.g\.|i\.e\.|etc\.?|viz\.|cf\.)", s, re.I):
        add("Low", "GR-6 (Latin abbreviations)", f"Latin abbreviation '{m.group(1)}'.", m.group(1),
            "Use 'for example' / 'that is', or omit it.")
    # GR-7: gender-specific words
    for m in re.finditer(r"\b(he|she|him|her|his|hers|himself|herself|man|woman|men|women|manpower)\b", s, re.I):
        add("Low", "GR-7 (gender-neutral language)", f"Gender-specific word '{m.group(1)}'.", m.group(1),
            "Use a neutral term (for example 'the operator', 'you', 'persons').")
    # GR-2: "use X to <verb>" hides the primary action
    m = re.match(r"^\s*use\s+.{1,40}?\s+to\s+(\w+)", s, re.I)
    if m and b.type in ("procedural", "safety"):
        add("Low", "GR-2 (primary action verb)", "The primary action is hidden behind 'use … to'.", m.group(0),
            f"Start with the action: '{m.group(1).capitalize()} … with …'.")
    # Rule 9.3: unapproved multi-word verbs / phrases from the dictionary
    if d.loaded:
        for phrase, alts in d.phrases:
            if phrase.search(s):
                add("Medium", "Rule 9.3 (phrasal verbs) / 1.1", f"'{phrase.search(s).group(0)}' is not approved.",
                    phrase.search(s).group(0),
                    "Alternatives: " + (", ".join(alts) or "none listed — change the sentence construction (Rule 9.1)"))
        # Rule 1.2 / 1.7: the command verb must be an approved (or technical) verb
        body0 = LABEL_RE.sub("", s)
        mm = re.match(r"^(?:(?:if|when|before|after|while)\b[^,]*,\s*)?(\w[\w\-]*)", body0, re.I)
        if b.type in ("procedural", "safety") and mm and is_imperative(body0, d):
            v = mm.group(1)
            lv = v.lower()
            if lv not in terms and lv not in ("do", "make") and not d.is_verb(lv) and not d.lookup_unapproved(v) \
                    and not d.pos_conflict(v) and lv not in d.phrase_verbs:
                e = d.lookup_approved(v)
                if e:
                    add("Medium", "Rule 1.2 (part of speech)",
                        f"'{v}' is approved only as {', '.join(e['pos'])}, not as a verb.", v,
                        "Use an approved verb (or a technical verb from your glossary).")
                else:
                    add("Medium", "Rule 1.7 / 1.12 (technical verbs)",
                        f"Command verb '{v}' is not in the dictionary — a technical verb, or a noun used as a verb?",
                        v, "Use an approved verb, or add it to terms.txt if it is a technical verb.")

    # procedural-only checks
    if b.type in ("procedural", "safety"):
        body = LABEL_RE.sub("", s)
        # more than one instruction (ignore the comma that ends a leading condition, Rule 5.4)
        main = re.sub(r"^\s*(?:if|when|before|after|while|until|as soon as)\b[^,]*,\s*", "", body, flags=re.I)
        extra = [m.group(0) for m in re.finditer(r"\b(?:and|then|,)\s+(?:then\s+)?(\w+)", main, re.I)
                 if m.group(1).lower() in COMMAND_VERBS or (d.loaded and d.is_verb(m.group(1)) and m.group(1).lower() not in STOP)]
        if extra and is_imperative(body, d):
            add("High", "Rule 5.2 (one instruction)",
                "Possibly more than one instruction in one sentence (acceptable only if the actions are simultaneous).",
                "; ".join(extra), "Put each instruction in its own step.")
        # condition after the command
        if is_imperative(body, d) and re.search(r",?\s+\b(if|when|unless|before)\b\s+[^,]+[.!]?$", body, re.I):
            add("Medium", "Rule 5.4 (condition first)",
                "A condition or prerequisite comes after the instruction.",
                suggestion="Put the condition before the command: 'If …, do …'.")
        # possible omitted article
        m = re.match(r"^\s*(\w+)\s+(\w+)\b(\s*[.!]|\s+(?:" + "|".join(PREPOSITIONS) + r")\b)", body, re.I)
        if m and m.group(1).lower() in COMMAND_VERBS and m.group(2).lower() not in STOP \
                and not re.match(r"^\d", m.group(2)) and m.group(2)[0].islower() and not m.group(2).lower().endswith("ly"):
            add("Low", "Rule 4.5 (articles)",
                f"Check for an omitted article: '{m.group(1)} {m.group(2)}'.", m.group(0).strip(),
                f"'{m.group(1)} the {m.group(2)}' (if it is a countable noun).")

    # noun clusters: 4+ consecutive content words with no function word, verb or punctuation
    for seg in re.split(r"[,:;()\"]", s):
        toks = words(seg)
        run: list[str] = []
        ext = toks + ["."]
        for idx, t in enumerate(ext):
            lt = t.lower()
            nxt = ext[idx + 1].lower() if idx + 1 < len(ext) else "."
            # A word that can be a verb ("control", "fuel") only ends the run when it is
            # inflected ("measures", "supplied") or is followed by what a verb takes.
            verb_here = (is_verb_form(lt) or (d.loaded and d.is_any_verb(lt))) and (
                nxt in STOP or nxt == "." or re.match(r"^\d", nxt)
                or (d.loaded and lt in d.approved and d.approved[lt]["lemma"] != lt)
                or (lt.endswith("s") and not lt.endswith("ss") and lt[:-1] in OTHER_VERBS))
            breaker = (lt in STOP or lt.endswith("ly") or lt == "." or verb_here or idx == 0)
            if breaker:
                if len(run) >= 4 and not all(re.match(r"^[\dA-Z\-]+$", r) for r in run):
                    add("Medium", "Rule 2.1 (multi-word nouns)", f"Possible multi-word noun of {len(run)} words.",
                        " ".join(run), "Keep to three words (Rule 2.1): use prepositions, or write the technical noun in full once and then a shorter form (Rule 2.2).")
                run = []
            else:
                run.append(t)


VERB_TRIGGERS = {"to", "can", "cannot", "must", "will", "do", "does", "did", "not", "you", "they",
                 "we", "it", "should", "may", "might", "could", "would", "shall", "then"}
BE_FORMS = {"is", "are", "was", "were", "be", "been", "being", "am"}


def usage_pos(toks: list[str], idx: int, imperative: bool) -> str | None:
    """Rough part of speech of toks[idx] from its position: 'v', 'n' or None (unknown)."""
    lw = toks[idx].lower()
    prev = toks[idx - 1].lower() if idx else ""
    prev2 = toks[idx - 2].lower() if idx > 1 else ""
    if lw in ("should", "would", "could", "might", "may", "shall", "ought", "must", "can", "will"):
        return "v"
    if idx == 0 and imperative:
        return "v"
    if prev.endswith("n't") or prev.endswith("n’t"):
        return "v"
    if prev in DETERMINERS or prev.endswith("'s") or re.match(r"^\d", prev):
        return "n"
    if prev in VERB_TRIGGERS:
        return "v"
    if lw.endswith("ed") and (prev in BE_FORMS or (prev.endswith("ly") and prev2 in BE_FORMS)
                              or prev in ("has", "have", "had")):
        return "v"
    if prev in COMMAND_VERBS or prev in PREPOSITIONS:
        return "n"
    return None


def check_dictionary(blocks: list[Block], d: Dictionary, terms: set[str], out: list[Finding]) -> list[str]:
    unknown: dict[str, int] = {}
    if not d.loaded:
        return []
    for b in blocks:
        if b.type == "heading":
            continue
        for n, s in enumerate(b.sentences, 1):
            body = LABEL_RE.sub("", s)
            toks = words(body)
            imper = b.type in ("procedural", "safety") and is_imperative(body, d)
            for idx, w in enumerate(toks):
                lw = w.lower()
                if re.match(r"^[\d\-./]+$", w) or lw in terms or len(lw) == 1:
                    continue
                if any(c.isdigit() for c in w) or (w.isupper() and len(w) > 1):
                    continue  # identifiers, part numbers, acronyms
                guess = usage_pos(toks, idx, imper)
                conflict = d.pos_conflict(w)
                if conflict:
                    apos, un = conflict
                    # Flag only when the position suggests the unapproved part of speech.
                    if guess and guess in un["pos"] and guess not in apos:
                        out.append(Finding(b.id, n, "Medium", "Rule 1.2 (part of speech)",
                                           f"'{w}' looks like a {guess} here; it is approved only as {', '.join(apos)}.",
                                           w, "Alternatives: " + (", ".join(un["alternatives"])
                                           or "none listed — change the sentence construction (Rule 9.1)")))
                    continue
                un = d.lookup_unapproved(w)
                if un and set(un["pos"]) <= {"v"} and guess != "v":
                    # Listed as unapproved only as a verb (pump, screw, bolt, gauge): as a noun
                    # it is usually a technical noun (Rule 1.5).
                    if guess is None:
                        unknown[lw + " (verb use not approved)"] = unknown.get(lw + " (verb use not approved)", 0) + 1
                    continue
                if un:
                    alts = ", ".join(un["alternatives"]) or \
                        "none listed — change the sentence construction (Rule 9.1), or see the standard's entry"
                    out.append(Finding(b.id, n, "Medium", "Rule 1.1 (unapproved word)",
                                       f"'{w}' is not approved.", w, f"Alternatives: {alts}"))
                elif not d.lookup_approved(w):
                    unknown[lw] = unknown.get(lw, 0) + 1
    return sorted(unknown, key=lambda k: (-unknown[k], k))


def check_blocks(blocks: list[Block], d: Dictionary, terms: set[str], limits: dict) -> list[Finding]:
    out: list[Finding] = []
    para_run: list[Block] = []
    for b in blocks:
        if b.type == "heading":
            continue
        for n, s in enumerate(b.sentences, 1):
            check_sentence(b, n, s, d, terms, limits, out)
        if b.type == "descriptive" and len(b.sentences) > limits["para"]:
            out.append(Finding(b.id, None, "Medium", "Rule 6.6 (paragraph length)",
                               f"{len(b.sentences)} sentences; the limit is {limits['para']}.",
                               b.text[:120], "Split into paragraphs with one topic each."))
        if b.kind in ("list_item", "step") and b.type == "procedural" and b.sentences \
                and not is_imperative(b.sentences[0], d):
            out.append(Finding(b.id, 1, "High", "Rule 5.3 (commands)",
                               "This step is not written as a command.", b.sentences[0][:120],
                               "Start the step with the action verb, or put a condition first: 'If …, do …'."))
        if b.type == "safety" and b.sentences and not is_imperative(b.sentences[0], d) \
                and not re.match(r"^\s*(if|when|before|after|while|during)\b", b.sentences[0], re.I):
            out.append(Finding(b.id, 1, "High", "Rule 7.2 (safety instruction start)",
                               f"{b.kind.upper()} does not start with a clear command or condition.",
                               b.sentences[0][:120], "Start with the command (or condition), then explain the risk (Rule 7.3)."))
        if b.kind == "note":
            for n, s in enumerate(b.sentences, 1):
                if is_imperative(s, d):
                    out.append(Finding(b.id, n, "High", "Rule 5.5 (notes give information only)",
                                       "A NOTE contains an instruction.", s[:120],
                                       "Move the instruction into a step; if it prevents injury or damage, "
                                       "make it a WARNING or CAUTION."))
    return out


# --------------------------------------------------------------------------- main
def build_blocks(raw: list[tuple[str, str]], forced: str, d: Dictionary) -> list[Block]:
    blocks = []
    for i, (kind, text) in enumerate(raw, 1):
        m = LABEL_RE.match(text)
        if m and kind != "heading":
            kind = m.group(1).lower()
            text = LABEL_RE.sub("", text).strip() or text
        blocks.append(Block(i, kind, text))
    # A run of consecutive list items is a procedure if most items start with a command.
    i = 0
    while i < len(blocks):
        if blocks[i].kind not in ("list_item", "step"):
            i += 1; continue
        j = i
        while j < len(blocks) and blocks[j].kind in ("list_item", "step"):
            j += 1
        run = blocks[i:j]
        imper = sum(is_imperative((split_sentences(b.text) or [""])[0], d) for b in run)
        if imper * 2 >= len(run) or any(b.kind == "step" for b in run):
            for b in run:
                b.in_proc_list = True
        i = j
    for b in blocks:
        b.type = classify(b, forced, d)
        b.sentences = [] if b.type == "heading" else split_sentences(b.text)
    return blocks


def to_markdown(blocks, findings, unknown, d: Dictionary, terms_used: bool) -> str:
    sev_order = {"High": 0, "Medium": 1, "Low": 2}
    counts = {k: sum(f.severity == k for f in findings) for k in sev_order}
    lines = ["# STE check (candidate findings — confirm each one)", "",
             f"Blocks: {len(blocks)} | Findings: High {counts['High']}, Medium {counts['Medium']}, Low {counts['Low']}",
             "Dictionary: " + ("loaded" if d.loaded else "NOT loaded — word checks skipped")
             + (" (built-in word list: words and alternatives, no meanings)"
                if d.loaded and d.source == "wordlist" else "")
             + (" | Project terms: loaded" if terms_used else ""), ""]
    for b in blocks:
        if b.type == "heading":
            lines.append(f"## [{b.id}] {b.text}")
            continue
        fs = sorted([f for f in findings if f.block == b.id], key=lambda f: (f.sentence or 0, sev_order[f.severity]))
        lines.append(f"**[{b.id}] {b.kind} · {b.type}** — {len(b.sentences)} sentence(s)")
        for n, s in enumerate(b.sentences, 1):
            lines.append(f"  {n}. ({count_words(s)} w) {s}")
        for f in fs:
            loc = f"s{f.sentence}" if f.sentence else "block"
            sug = f" → {f.suggestion}" if f.suggestion else ""
            lines.append(f"  - **{f.severity}** [{loc}] {f.rule}: {f.issue} `{f.excerpt}`{sug}")
        lines.append("")
    if unknown:
        lines += ["## Words not in the dictionary (technical names, or need replacing?)", ", ".join(unknown), ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", "-i", required=True, help="File (.txt .md .docx .pdf .html) or - for stdin")
    ap.add_argument("--format", "-f", choices=["md", "json"], default="md")
    ap.add_argument("--type", "-t", choices=["auto", "procedural", "descriptive"], default="auto")
    ap.add_argument("--dictionary", default=str(DEFAULT_DICT))
    ap.add_argument("--terms", default=str(DEFAULT_TERMS), help="Project glossary, one term per line")
    ap.add_argument("--max-proc", type=int, default=20)
    ap.add_argument("--max-desc", type=int, default=25)
    ap.add_argument("--max-para", type=int, default=6)
    a = ap.parse_args(argv)

    d = load_dictionary(Path(a.dictionary))
    terms: set[str] = set()
    tp = Path(a.terms)
    if tp.exists():
        for line in tp.read_text(encoding="utf-8").splitlines():
            # "term  # category: reason" — the comment after the term is not a term
            line = re.split(r"\s#", line, maxsplit=1)[0].strip()
            if line and not line.startswith("#"):
                terms.update(w.lower() for w in words(line))
    limits = {"proc": a.max_proc, "desc": a.max_desc, "para": a.max_para}

    blocks = build_blocks(read_input(a.input), a.type, d)
    findings = check_blocks(blocks, d, terms, limits)
    unknown = check_dictionary(blocks, d, terms, findings)

    if a.format == "json":
        json.dump({"dictionary_loaded": d.loaded, "dictionary_source": d.source, "limits": limits,
                   "blocks": [asdict(b) for b in blocks],
                   "findings": [asdict(f) for f in findings],
                   "words_not_in_dictionary": unknown}, sys.stdout, indent=2, ensure_ascii=False)
        print()
    else:
        print(to_markdown(blocks, findings, unknown, d, bool(terms)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
