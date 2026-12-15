#!/usr/bin/env bash
# Smoke tests for the checker. Run from anywhere: tests/run_tests.sh
# Word checks run from the committed word list (data/wordlist.json); the tests
# marked "dictionary:" additionally need data/dictionary.json (built with
# install.sh --source <your copy of the standard>).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
CHECK="python3 $ROOT/skills/ste100-review/scripts/ste_check.py"
LOOKUP="python3 $ROOT/skills/ste100-review/scripts/ste_lookup.py"
S="$ROOT/tests/samples"
DATA="$ROOT/skills/ste100-review/data"
fail=0

count() { # file severity
  $CHECK -i "$1" --format json | python3 -c "import json,sys; d=json.load(sys.stdin); print(sum(f['severity']=='$2' for f in d['findings']))"
}
expect() { # description actual op expected
  if [ "$2" "$3" "$4" ]; then echo "ok   - $1 ($2)"; else echo "FAIL - $1 (got $2, want $3 $4)"; fail=1; fi
}

expect "non-STE procedure has High findings"      "$(count "$S/sample.md" High)" -ge 4
expect "non-STE .docx has High findings"          "$(count "$S/coolant_filter.docx" High)" -ge 4
expect "descriptive text has Medium findings"     "$(count "$S/desc.txt" Medium)" -ge 2
expect "STE rewrite has no High findings"         "$(count "$S/coolant_filter_ste.md" High)" -eq 0
expect "STE rewrite has no Medium findings"       "$(count "$S/coolant_filter_ste.md" Medium)" -eq 0

# specific rules
has() { $CHECK -i "$1" | grep -q -- "$2"; }
for pair in "sample.md|Rule 5.5" "sample.md|Rule 7.2" "sample.md|Rule 5.3" "sample.md|Rule 8.1" \
            "desc.txt|Rule 6.6" "desc.txt|Rule 2.1" "desc.txt|GR-6" "desc.txt|GR-7" \
            "coolant_filter.docx|Rule 5.2"; do
  f="${pair%%|*}"; r="${pair#*|}"
  if has "$S/$f" "$r"; then echo "ok   - $f reports $r"; else echo "FAIL - $f should report $r"; fail=1; fi
done

# word count rules 8.5/8.6: parentheses and quoted text count as one word
n=$(echo 'Set the switch (item 4, on the left panel) to "OFF POSITION".' | $CHECK -i - --format json \
    | python3 -c "import json,sys,re; d=json.load(sys.stdin); print(d['blocks'][0]['sentences'][0])" >/dev/null; \
    echo 'Set the switch (item 4, on the left panel) to "OFF POSITION".' | $CHECK -i - | grep -o '([0-9]* w)' | head -1)
expect "parentheses and quotes count as one word" "$n" = "(6 w)"

# word-list fallback: word checks must work with no dictionary.json (no PDF).
# Point --dictionary at a missing file in a copy of data/ that has only the word list.
# sentence splitter: a sentence can start with a backtick (markdown code span)
n=$(echo 'The spec MUST hold `a`, `b` and `c`. `a` is the service project.' | $CHECK -i - --format json \
    | python3 -c "import json,sys; d=json.load(sys.stdin); print(len(d['blocks'][0]['sentences']))")
expect "sentence splits after a period before a backtick" "$n" = "2"
# word count: a code span is one word (identifier, Rule 8.7)
n=$(echo 'Set the field `cr[1.2.3]` to `true`.' | $CHECK -i - | grep -o '([0-9]* w)' | head -1)
expect "a code span counts as one word" "$n" = "(6 w)"

if [ -f "$DATA/wordlist.json" ]; then
  WL="$(mktemp -d)"
  trap 'rm -rf "$WL"' EXIT
  cp "$DATA/wordlist.json" "$WL/"
  out="$(echo 'Utilize the tool prior to the check.' | $CHECK -i - --dictionary "$WL/dictionary.json" --format json)"
  if echo "$out" | python3 -c "import json,sys; d=json.load(sys.stdin); sys.exit(0 if d['dictionary_loaded'] and d['dictionary_source']=='wordlist' else 1)"; then
    echo "ok   - word list: loaded as fallback when dictionary.json is absent"
  else echo "FAIL - word list: not used as fallback"; echo "$out" | head -5; fail=1; fi
  if echo "$out" | grep -qi "'utilize' is not approved"; then
    echo "ok   - word list: unapproved words reported"
  else echo "FAIL - word list: 'utilize' not reported"; echo "$out" | grep -o '"issue": "[^"]*"' | head -5; fail=1; fi
  if echo "$out" | grep -q "Alternatives: USE (v)"; then
    echo "ok   - word list: alternatives reported"
  else echo "FAIL - word list: no alternative for 'utilize'"; fail=1; fi
  if $LOOKUP --help >/dev/null 2>&1 && [ ! -f "$DATA/dictionary.json" ]; then
    # no user dictionary here: ste_lookup must answer from the word list
    if $LOOKUP utilize | grep -q "USE (v)" && $LOOKUP check | grep -q "APPROVED CHECK"; then
      echo "ok   - word list: ste_lookup answers from the built-in list"
    else echo "FAIL - word list: ste_lookup does not use the word list"; fail=1; fi
  fi
else
  echo "FAIL - data/wordlist.json is missing from the skill"; fail=1
fi

if [ -f "$ROOT/skills/ste100-review/data/dictionary.json" ]; then
  # glossary: words in a "# category: reason" comment after a term are not terms
  T="$(mktemp)"; printf 'upload  # verb, cat. 2: "send" loses the direction\n' > "$T"
  if echo 'The upload loses the direction.' | $CHECK -i - --terms "$T" | grep -q "^loses"; then
    echo "ok   - glossary: words in a comment are not accepted as terms"
  else echo "FAIL - glossary: a word in a comment was accepted as a term"; fail=1; fi
  rm -f "$T"
  has "$S/sample.md" "Rule 1.1" && echo "ok   - dictionary: unapproved words reported" || { echo "FAIL - dictionary checks"; fail=1; }
  ! $CHECK -i "$S/coolant_filter_ste.md" | grep -q "'pump' is not approved" && echo "ok   - dictionary: technical nouns not flagged"
else
  echo "skip - dictionary tests (no data/dictionary.json; run ./install.sh --link --source <your copy>)"
fi
exit $fail
