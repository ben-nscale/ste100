# ste100

A Claude skill that reviews technical text against **ASD-STE100 Simplified Technical
English** (Issue 9, 2025) and rewrites it to comply.

Point it at a snippet or a document (.docx, .pdf, .md, .txt, .html) and it returns:

1. a short summary,
2. a findings table that cites the official rule numbers (e.g. *Rule 5.2*, *GR-6*),
3. the rewritten STE text, with the original structure kept,
4. questions for the author where the source is ambiguous.

## Contents

```
skills/ste100-review/        the skill (what gets installed)
  SKILL.md                   instructions Claude follows
  references/rules.md        the 53 writing rules + 8 general recommendations, summarised
  scripts/ste_check.py       mechanical checker (length, voice, -ing, multi-word nouns,
                             unapproved words, phrasal verbs, notes/warnings, GR checks)
  scripts/ste_lookup.py      dictionary lookup: approved meaning, or alternatives
  scripts/build_dictionary.py  builds the dictionary from your copy of the standard
  data/terms.txt             your project glossary of technical nouns/verbs (tracked)
install.sh                   install / update / link / package / uninstall
tests/                       smoke tests and sample documents
```

## The STE dictionary is not in this repo

ASD-STE100 and its dictionary are ASD copyright. The standard is a free download from
[asd-europe.org](https://asd-europe.org/standards-specifications/simplified-technical-english),
so each user builds the dictionary locally from their own copy. `data/dictionary.json`
and `data/ste_source.txt` are git-ignored; do not commit them, or the `.skill` package
that contains them.

Without the dictionary the checker still runs every rule check; only the word checks
(unapproved words, part of speech, phrasal verbs) are skipped.

## Install

Requires `python3` (the macOS default 3.9 is fine).

```bash
git clone git@github.com:ben-nscale/ste100.git
cd ste100

# Claude Code: copy into ~/.claude/skills and build the dictionary from your copy
./install.sh --source ~/Downloads/ASD-STE100-Issue-9.pdf

# Claude app: also build dist/ste100-review.skill, then upload it in the app
./install.sh --package
```

| Command | What it does |
|---|---|
| `./install.sh --source FILE` | Build the dictionary from your PDF or `.txt` export, then install. |
| `./install.sh` | Install or update. Keeps the dictionary and an edited `terms.txt` from your existing install. |
| `./install.sh --link` | Symlink `~/.claude/skills/ste100-review` to the repo, so edits are live. The dictionary is built into the repo folder (git-ignored). |
| `./install.sh --package [DIR]` | Also build `ste100-review.skill` (default `dist/`) for the Claude app. |
| `./install.sh --package --no-install` | Only build the `.skill` file. |
| `./install.sh --dest DIR` | Install into another skills folder. |
| `./install.sh --uninstall` | Remove the installed skill. |

Reading the PDF needs `pdftotext` (`brew install poppler`) or `pip install pypdf`.
If the PDF gives no usable text, export it to `.txt` and pass that instead; the
parser was validated against a text export of Issue 9 (873 of 875 approved entries,
and an exact match with the standard's own list of approved verbs).

## Use

In Claude, ask for an STE review, for example:

> Check `~/Documents/coolant-filter-procedure.docx` against STE and give me a rewrite.

> Is "ensure" an approved STE word?

You can also run the tools directly:

```bash
cd ~/.claude/skills/ste100-review
python3 scripts/ste_check.py -i procedure.docx            # readable report
python3 scripts/ste_check.py -i procedure.docx -f json    # machine-readable
python3 scripts/ste_lookup.py utilize perform check       # dictionary lookups
python3 scripts/ste_lookup.py --examples suitable         # with STE / non-STE examples
```

The checker's findings are candidates, not verdicts: Claude confirms each one, drops
false positives (e.g. technical nouns) and adds what a script cannot judge (meaning,
ambiguity, approved-meaning misuse).

## Glossary

Add your technical nouns and verbs (part names, tools, units, process verbs) to
`skills/ste100-review/data/terms.txt`, one per line. Listed words are accepted by the
checker. Commit the file to share it with your team; `./install.sh` keeps a locally
edited copy on update.

## Tests

```bash
tests/run_tests.sh
```

Dictionary tests run only when `skills/ste100-review/data/dictionary.json` exists
(for example after `./install.sh --link --source FILE`).
