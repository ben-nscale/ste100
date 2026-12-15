---
name: ste100-review
description: Review technical text against ASD-STE100 Simplified Technical English (STE, Issue 9) and rewrite it to comply. Use whenever the user wants a document, procedure, manual section, work instruction, warning/caution or snippet checked for STE, "Simplified Technical English", "ASD-STE100", "STE100", controlled language, or STE word approval ("is X an approved word?"), or asks to "STE-ify", simplify or rewrite technical instructions to the standard — even if they only paste text and say "check this against STE".
---

# ASD-STE100 review and rewrite

This skill checks technical text against ASD-STE100 Simplified Technical English,
Issue 9 (2025), and produces (1) a findings report and (2) a rewritten version that
follows the standard.

The scripts do the mechanical work: sentence and paragraph length, word counts by the
standard's rules, passive voice, complex verb forms, -ing forms, multi-word nouns,
unapproved words and phrasal verbs (with the dictionary's alternatives), part-of-speech
misuse, notes that contain instructions, warning structure, contractions, semicolons,
Latin abbreviations and gendered words. You do the parts that need judgement: what
each sentence is for, keeping the technical meaning, choosing approved words, and
restructuring. Script output is a list of leads to confirm, not verdicts — heuristics
give false positives, and the reader should only see findings you have checked.

## Files

- `scripts/ste_check.py` — the checker (`--help` for options). Reads .txt, .md,
  .docx, .pdf, .html, or stdin (`-i -`).
- `scripts/ste_lookup.py WORD…` — dictionary lookup: approved meaning and forms, or
  alternatives for an unapproved word. `--examples` prints the full dictionary entry
  (with STE and non-STE examples) from the user's copy. Use it while rewriting.
  Without the user's copy it answers from the committed word list (no meanings).
- `references/rules.md` — the 53 writing rules and 8 general recommendations,
  summarised with their official numbers. Read it before your first review in a
  session.
- `data/dictionary.json` — approved (~870) and unapproved (~1,300) entries, built
  from the user's copy of the standard. Has the approved meanings.
- `data/wordlist.json` — the committed word list: the same words, parts of speech,
  forms and alternatives, but no meanings (ASD copyright). When `dictionary.json`
  is absent, the tools use this list, so word checks still work.
- `data/ste_source.txt` — the user's copy of the standard as text. Search it (grep)
  when you need the exact wording of a rule or a dictionary entry.
- `data/terms.txt` — the user's project glossary: one technical noun or technical
  verb per line, with an optional `# category: reason` comment after it. Listed words
  are accepted and not flagged. Add to it only through step 5 below.
- `scripts/build_dictionary.py` — builds `dictionary.json` (and `ste_source.txt` with
  `--save-text`) from the user's copy of the standard (PDF or text).
- `scripts/derive_wordlist.py` — derives the committed `wordlist.json` from a built
  `dictionary.json` (maintainer tool; the committed file is what installs use).

If `data/dictionary.json` is missing, the checker and `ste_lookup.py` use
`data/wordlist.json`: word checks run, but the approved meanings are not available
and `ste_lookup.py --examples` says so. To get them, the user runs, from their clone
of the skill's repo, `./install.sh --source /path/to/ASD-STE100.pdf`, or directly
`python3 scripts/build_dictionary.py /path/to/ASD-STE100.pdf --save-text
data/ste_source.txt` in this skill's folder. The PDF is a free download from
https://asd-europe.org/standards-specifications/simplified-technical-english.

## Workflow

### 1. Get the text

- Snippet in chat → write it to a scratch `.txt` file.
- File → pass it straight to the checker. For a long document, check it all but
  report section by section.
- Keep the structure (headings, numbered steps, WARNING/CAUTION/NOTE blocks, lists).
  The checker uses it to decide the text type, and the rewrite must keep it.

### 2. Run the checker

```bash
python3 scripts/ste_check.py --input text.txt --format md      # readable
python3 scripts/ste_check.py --input text.txt --format json    # for long documents
```

Options: `--type procedural|descriptive` to override the automatic text-type guess
(do this when the user tells you, or when the guess is plainly wrong);
`--terms path` for another glossary; `--max-proc` / `--max-desc` only if the user's
organisation sets different limits. Run from the skill directory or use full paths.

How the text type is decided: numbered/bulleted steps and blocks that open with a
command are **procedural** (20 words, Rule 5.1); other paragraphs are **descriptive**
(25 words, Rule 6.3; 6 sentences per paragraph, Rule 6.6); WARNING/CAUTION blocks are
**safety instructions** (Rules 7.1–7.3).

### 3. Confirm and add to the findings

Go through the output sentence by sentence.

Drop false positives, for example:
- A "passive" that is a past participle used as an adjective ("the valve is closed"
  describing a state — Rule 3.3 allows it).
- An -ing word that is part of a technical noun ("landing gear", "cleaning agent").
  The checker marks these Low and asks you to confirm.
- A possible multi-word noun that is really a noun + verb.

Decide on the "Words not in the dictionary" list: most are technical nouns (parts,
tools, materials, units, locations — Rule 1.5) and are fine. A general-language word
on that list is not approved (Rule 1.1) and needs replacing. Words marked
"(verb use not approved)" are fine as nouns ("the pump") but must not be used as verbs
("pump the fluid" → "move the fluid with the pump").

Add what the script cannot see:
- More than one instruction in a step (Rule 5.2), or a condition after the command
  (Rule 5.4) when the script missed it.
- Approved words used with a meaning that is not approved (Rule 1.3) — check with
  `ste_lookup.py`; e.g. ABOUT means only "concerned with", not "approximately".
- Omitted articles or "that" (Rule 4.2, 4.5, GR-1), ambiguous "it/this/they"
  (GR-3, GR-4), ambiguous "with" (GR-2).
- Vague instructions ("as required", "correctly") — say what value or condition is
  missing.
- Inconsistent names for the same item (Rule 1.11, 9.4).
- Technical nouns used as verbs (Rule 1.7), e.g. "Torque the bolts".

### 4. Rewrite

- Keep the technical meaning exactly. Values, tolerances, part numbers, torques,
  references and all safety content must survive. If the source is ambiguous, do not
  invent the missing fact: write the best compliant version and list a question for
  the author.
- Keep the structure. Split a long step into more steps rather than merging.
- Replace unapproved words with the dictionary's alternatives (`ste_lookup.py`); when
  a word-for-word replacement does not work, change the sentence construction
  (Rule 9.1). `--examples` shows how the standard rewrites similar sentences.
- Safety instructions: signal word, then the command or condition, then the risk.
- Re-run the checker on the rewrite and fix anything new. The rewrite should come back
  clean, apart from findings you can justify (usually technical nouns).

### 5. Glossary and change-form decisions

Sometimes a compliant rewrite loses meaning or turns vague: "the item", "the unit",
"send" where the source named a specific part or a specific operation. Do not accept
that loss, and do not quietly keep the unapproved word. Decide which case it is:

1. **A technical noun or verb is missing.** The word names a specific thing or a
   specific operation in the user's field. It is a glossary candidate only if all of
   these are true:
   - It fits one of the standard's technical-noun categories (Rule 1.5) or
     technical-verb categories (Rule 1.12). Grep `data/ste_source.txt` for
     "Rule 1.5 You can use" and "Rule 1.12 You can use" (second match each) to read
     them; give the category number. Without the source copy, use the category
     summaries in `references/rules.md` (Rules 1.5 and 1.12 notes).
   - No approved word, and no change of sentence construction (Rule 9.1), keeps the
     meaning. Try both with `ste_lookup.py --examples` before you propose it.
   - It is not slang, a regional word or jargon (Rule 1.10), and the same item does not
     already have a name in `terms.txt` (Rule 1.11).
   - A technical verb is used only as a verb, a technical noun only as a noun
     (Rules 1.7, 1.13).

   Keep the word in the rewrite and propose it under **Suggested glossary additions**.
   Do not edit `terms.txt` until the user agrees: the file is shared with their team.
   When they agree, add one line per term in this form:

   ```
   upload  # technical verb, cat. 2 (computer processes): "send" loses the direction
   ```

2. **A general-language word seems necessary.** It fits no technical category (for
   example "ensure", "fine", "question"). It never goes in the glossary: that would
   switch off Rule 1.1 for everyone. Change the sentence construction until it works.
   If nothing keeps the meaning, write the best compliant version, list it under
   **Questions for the author**, and offer a draft **STEMG change form** (the word, its
   part of speech, the meaning needed, the sentence, and why no approved word fits).
   The user sends it to stemg@asd-ste100.org — never send it yourself.

If a word fails a test in case 1, treat it as case 2.

### 6. Report

Default output, in this order:

1. **Summary** — two or three lines: text type(s), number of findings by severity,
   the most common problems.
2. **Findings table** — one row per confirmed finding:

   | # | Location | Original (short) | Rule | Issue | Fix |

   Location = section/step/paragraph and sentence number. Rule = official number
   (e.g. "5.2", "GR-6"). Severity: **High** — safety-instruction structure, notes with
   instructions, more than one instruction per step, steps that are not commands,
   anything that makes the meaning unclear; **Medium** — length limits, passive,
   complex verbs, -ing verbs, unapproved words, multi-word nouns, wrong part of speech;
   **Low** — punctuation, contractions, spelling, Latin abbreviations, style.
3. **Rewritten text** — the full STE version, same structure as the original.
4. **Questions for the author** — only when something was ambiguous.
5. **Suggested glossary additions** — only when step 5 found candidates:

   | Term | Noun/verb | Category | Rule | Meaning lost without it |

   Then ask the user whether to add them to `data/terms.txt`.
6. **Draft change form** — only when step 5 found a general-word gap and the user
   wants one.

For a snippet, put all of this in the reply. For a whole document, give the summary
and the top findings in the reply, and the full report and rewrite as a file (a .docx
in → a .docx out, unless the user asks for something else). If the user only wants
findings, or only the rewrite, give only that.

## Example

Input (one procedural step):
> Before removing the access panel, the power should be switched off and it is
> important to make sure that the capacitors have been fully discharged, which can take
> up to five minutes.

Confirmed findings (abridged): not a command (5.3); three instructions in one sentence
(5.2); 32 words (5.1); -ing verb "removing" (3.5); passive "be switched off",
"have been … discharged" (3.6, 3.4); unapproved "should", "switched off", "discharged"
(1.1, 9.3).

Rewrite:
> 1. Set the power switch to OFF.
> 2. Wait 5 minutes.
> 3. Measure the voltage across the capacitors. Make sure that the voltage is 0 V.
> 4. Remove the access panel.

Question for the author: is a voltage check acceptable here, or does the source mean
only "wait 5 minutes"?

## Copyright

ASD-STE100 and its dictionary are copyright ASD. `data/ste_source.txt` and
`data/dictionary.json` come from the user's own copy and are for their use only; do
not quote large parts of them back or publish them. `data/wordlist.json` carries
words, parts of speech, forms and alternative word references only — no meanings or
examples. Quote single entries or rules when a finding needs them.
