# ste100

This Claude skill examines technical text for agreement with **ASD-STE100 Simplified
Technical English** (STE), Issue 9, 2025. Then, the skill writes the text again in STE.

Give the skill a short text or a document (.docx, .pdf, .md, .txt, .html). The skill
gives you these items:

1. A short description of the results.
2. A table of problems. Each problem refers to the official rule number (for example,
   *Rule 5.2* or *GR-6*).
3. The text in STE. The text keeps the initial structure.
4. Questions for the author, if the source text is not clear.

## Contents

```
skills/ste100-review/        the skill (what gets installed)
  SKILL.md                   instructions that Claude obeys
  references/rules.md        short description of the 53 writing rules and 8 general recommendations
  scripts/ste_check.py       automatic checker (length, voice, -ing, multi-word nouns,
                             unapproved words, phrasal verbs, notes/warnings, GR checks)
  scripts/ste_lookup.py      dictionary lookup: approved meaning, or alternatives
  scripts/build_dictionary.py  makes the dictionary from your copy of the standard
  scripts/derive_wordlist.py refreshes data/wordlist.json from a built dictionary
  data/wordlist.json         the committed word list (see below)
  data/terms.txt             your project glossary of technical nouns and verbs (tracked)
install.sh                   install / update / link / package / uninstall
tests/                       smoke tests and sample documents
```

## Word data

The skill knows the words of the standard out of the box. `data/wordlist.json` is
committed with every dictionary word of Issue 9: approved words with their part of
speech and forms, and unapproved words with the approved alternatives (as word
references, for example `USE (v)`). It has no meanings, definitions or examples —
those parts are ASD copyright, so the file carries facts only. With the word list,
the checker does all the rule checks and the word checks on a plain install.

The full dictionary (`data/dictionary.json`, Git ignores it) adds the approved
meanings, the "for other meanings use" words, and the entry text that
`ste_lookup.py --examples` shows. You make it from your own copy of the standard:

ASD-STE100 is ASD copyright. You can download the standard free of charge from
[asd-europe.org](https://asd-europe.org/standards-specifications/simplified-technical-english).
Each user makes the dictionary on their computer from their copy of the standard.

Git ignores `data/dictionary.json` and `data/ste_source.txt`. Do not commit these
files. Do not commit a `.skill` package that contains these files.

If there is no dictionary, the checker does all the rule checks and the word
checks from the committed word list. `ste_lookup.py --examples` and the approved
meanings need the dictionary.

## Install

You must have `python3`. The macOS default version (3.9) is satisfactory.

```bash
git clone git@github.com:ben-nscale/ste100.git
cd ste100

# Claude Code: install the skill. Word checks work from the committed word list.
./install.sh

# With your copy of the standard, the dictionary adds meanings and examples:
./install.sh --source ~/Downloads/ASD-STE100-Issue-9.pdf

# Claude app: also make dist/ste100-review.skill, then upload it in the app
./install.sh --package
```

| Command | Result |
|---|---|
| `./install.sh --source FILE` | Makes the dictionary from your PDF or `.txt` export. Then installs the skill. |
| `./install.sh` | Installs or updates the skill. Keeps the dictionary and your changes to `terms.txt` from the installed skill. |
| `./install.sh --link` | Makes a symlink from `~/.claude/skills/ste100-review` to the repo. Changes in the repo apply immediately. The dictionary goes into the repo folder (Git ignores it). |
| `./install.sh --package [DIR]` | Also makes `ste100-review.skill` for the Claude app. The default folder is `dist/`. |
| `./install.sh --package --no-install` | Makes only the `.skill` file. |
| `./install.sh --dest DIR` | Installs the skill into a different skills folder. |
| `./install.sh --uninstall` | Removes the installed skill. |

To read the PDF, the installer must have `pdftotext` (`brew install poppler`) or
`pypdf` (`pip install pypdf`).

If the PDF does not give satisfactory text, export the PDF to `.txt`. Then use the
`.txt` file with `--source`. We tested the parser with a text export of Issue 9:

- The parser found 873 of the 875 approved entries.
- The list of approved verbs from the parser is the same as the list in the standard.

## Use

In Claude, tell Claude to do an STE check. Examples:

> Check `~/Documents/coolant-filter-procedure.docx` against STE and give me a rewrite.

> Is "ensure" an approved STE word?

You can also operate the tools from a terminal:

```bash
cd ~/.claude/skills/ste100-review
python3 scripts/ste_check.py -i procedure.docx            # report for persons
python3 scripts/ste_check.py -i procedure.docx -f json    # report for other tools
python3 scripts/ste_lookup.py utilize perform check       # dictionary lookups
python3 scripts/ste_lookup.py --examples suitable         # with STE and non-STE examples
```

The checker shows possible problems. Claude examines each possible problem:

- Claude removes incorrect results (for example, technical nouns).
- Claude adds problems that a script cannot find (meaning, text that is not clear, an
  approved word with a meaning that is not approved).

## Glossary

Add your technical nouns and technical verbs to
`skills/ste100-review/data/terms.txt`. Examples are part names, tools, and units.
Write one word on each line. The checker accepts the words in this file.

Before you add a word, make sure that:

- The word is in a technical-noun category (Rule 1.5) or a technical-verb category
  (Rule 1.12).
- No approved word and no different sentence keeps the meaning.

After the word, write the category. Then write why the word is necessary:

```
upload  # technical verb, cat. 2 (computer processes): "send" loses the direction
```

Do not add general words (for example, "ensure" or "fine"). If no approved word keeps
the meaning, Claude writes a draft change form. You can send the change form to the
STE Maintenance Group (STEMG).

When Claude finds a possible glossary word, Claude shows it in the report. Claude adds
the word to `terms.txt` only after you agree.

To share the file with your team, commit it. When you update the skill, `./install.sh`
keeps the changes that you made to your local copy.

## Tests

```bash
tests/run_tests.sh
```

The dictionary tests (meanings, examples, glossary interaction with the full
dictionary) operate only if `skills/ste100-review/data/dictionary.json` is
available. The word-list tests always operate. For example, the dictionary is
available after `./install.sh --link --source FILE`.
