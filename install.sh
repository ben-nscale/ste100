#!/usr/bin/env bash
# Install the ste100-review skill from this repo.
#
#   ./install.sh --source ~/Downloads/ASD-STE100-Issue-9.pdf   # first install: build the dictionary
#   ./install.sh                                              # update: keeps your dictionary and terms.txt
#   ./install.sh --link                                       # symlink: edits in the repo are live
#   ./install.sh --package                                    # also build dist/ste100-review.skill for the Claude app
#   ./install.sh --package --no-install                       # only build the .skill file
#   ./install.sh --uninstall
#
# Options:
#   --source PATH   Your copy of ASD-STE100 Issue 9 (PDF, or a .txt export of it).
#                   Builds data/dictionary.json and data/ste_source.txt.
#   --dest DIR      Skills folder to install into (default: ~/.claude/skills).
#   --link          Symlink DIR/ste100-review to this repo instead of copying.
#   --package [DIR] Build ste100-review.skill (default DIR: ./dist). Upload it in the
#                   Claude app.
#   --no-install    Skip installing (use with --package).
#   --uninstall     Remove DIR/ste100-review.
#
# The dictionary and the text of the standard are ASD copyright. They are built on your
# machine from your own copy and are never committed to git (see .gitignore).
set -euo pipefail

NAME="ste100-review"
REPO="$(cd "$(dirname "$0")" && pwd -P)"
SRC_SKILL="$REPO/skills/$NAME"
DEST_DIR="$HOME/.claude/skills"
SOURCE=""
LINK=0
PACKAGE=""
INSTALL=1
UNINSTALL=0

die() { echo "error: $*" >&2; exit 1; }
info() { echo "==> $*"; }

while [ $# -gt 0 ]; do
  case "$1" in
    --source) [ $# -ge 2 ] || die "--source needs a path"; SOURCE="$2"; shift 2 ;;
    --dest) [ $# -ge 2 ] || die "--dest needs a directory"; DEST_DIR="$2"; shift 2 ;;
    --link) LINK=1; shift ;;
    --package)
      if [ $# -ge 2 ] && [ "${2#--}" = "$2" ]; then PACKAGE="$2"; shift 2; else PACKAGE="$REPO/dist"; shift; fi ;;
    --no-install) INSTALL=0; shift ;;
    --uninstall) UNINSTALL=1; shift ;;
    -h|--help) sed -n '2,24p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown option: $1 (see --help)" ;;
  esac
done

command -v python3 >/dev/null 2>&1 || die "python3 is required"
PYTHON="$(command -v python3)"
[ -f "$SRC_SKILL/SKILL.md" ] || die "skill not found at $SRC_SKILL"
TARGET="$DEST_DIR/$NAME"

if [ "$UNINSTALL" = 1 ]; then
  if [ -L "$TARGET" ]; then rm "$TARGET"; info "Removed link $TARGET"
  elif [ -d "$TARGET" ]; then rm -rf "$TARGET"; info "Removed $TARGET"
  else info "Nothing installed at $TARGET"; fi
  exit 0
fi

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

# --- 1. Where the data files come from: --source > repo copy > installed copy -----------
DATA_FROM=""
if [ -n "$SOURCE" ]; then
  [ -f "$SOURCE" ] || die "source file not found: $SOURCE"
  info "Building the STE dictionary from $SOURCE"
  mkdir -p "$STAGE/data"
  python3 "$SRC_SKILL/scripts/build_dictionary.py" "$SOURCE" \
    --out "$STAGE/data/dictionary.json" --save-text "$STAGE/data/ste_source.txt"
  DATA_FROM="$STAGE/data"
elif [ -f "$SRC_SKILL/data/dictionary.json" ]; then
  DATA_FROM="$SRC_SKILL/data"
elif [ -f "$TARGET/data/dictionary.json" ] && [ ! -L "$TARGET" ]; then
  mkdir -p "$STAGE/data"
  cp "$TARGET/data/dictionary.json" "$STAGE/data/"
  [ -f "$TARGET/data/ste_source.txt" ] && cp "$TARGET/data/ste_source.txt" "$STAGE/data/"
  DATA_FROM="$STAGE/data"
  info "Keeping the dictionary from your existing install"
fi

# --- 2. Stage the skill -----------------------------------------------------------------
mkdir -p "$STAGE/$NAME"
cp -R "$SRC_SKILL/." "$STAGE/$NAME/"
find "$STAGE/$NAME" -name '__pycache__' -type d -prune -exec rm -rf {} +
find "$STAGE/$NAME" -name '.DS_Store' -delete
if [ -n "$DATA_FROM" ] && [ "$DATA_FROM" != "$SRC_SKILL/data" ]; then
  cp "$DATA_FROM/dictionary.json" "$STAGE/$NAME/data/"
  [ -f "$DATA_FROM/ste_source.txt" ] && cp "$DATA_FROM/ste_source.txt" "$STAGE/$NAME/data/"
fi
# Keep the user's own glossary if they have edited the installed one.
if [ -f "$TARGET/data/terms.txt" ] && [ ! -L "$TARGET" ] \
   && ! cmp -s "$TARGET/data/terms.txt" "$SRC_SKILL/data/terms.txt"; then
  cp "$TARGET/data/terms.txt" "$STAGE/$NAME/data/terms.txt"
  info "Keeping your edited data/terms.txt"
fi

# --- 3. Install ---------------------------------------------------------------------------
if [ "$INSTALL" = 1 ]; then
  mkdir -p "$DEST_DIR"
  if [ "$LINK" = 1 ]; then
    # Data built from --source goes into the repo copy (git-ignored) so the link sees it.
    if [ -n "$SOURCE" ]; then
      cp "$STAGE/data/dictionary.json" "$STAGE/data/ste_source.txt" "$SRC_SKILL/data/"
    elif [ -n "$DATA_FROM" ] && [ "$DATA_FROM" != "$SRC_SKILL/data" ]; then
      cp "$STAGE/$NAME/data/dictionary.json" "$SRC_SKILL/data/"
      [ -f "$STAGE/$NAME/data/ste_source.txt" ] && cp "$STAGE/$NAME/data/ste_source.txt" "$SRC_SKILL/data/"
    fi
    if ! cmp -s "$STAGE/$NAME/data/terms.txt" "$SRC_SKILL/data/terms.txt"; then
      cp "$STAGE/$NAME/data/terms.txt" "$SRC_SKILL/data/terms.txt"
      info "Copied your glossary into the repo's data/terms.txt (tracked in git — commit it to share)"
    fi
    if [ -e "$TARGET" ] && [ ! -L "$TARGET" ]; then
      BACKUP="$TARGET.bak.$(date +%Y%m%d%H%M%S)"
      mv "$TARGET" "$BACKUP"; info "Moved the existing copy to $BACKUP"
    fi
    ln -sfn "$SRC_SKILL" "$TARGET"
    info "Linked $TARGET -> $SRC_SKILL"
  else
    [ -L "$TARGET" ] && rm "$TARGET"
    rm -rf "$TARGET"
    cp -R "$STAGE/$NAME" "$TARGET"
    info "Installed to $TARGET"
  fi
fi

# --- 4. Package for the Claude app -----------------------------------------------------
if [ -n "$PACKAGE" ]; then
  mkdir -p "$PACKAGE"
  OUT="$(cd "$PACKAGE" && pwd -P)/$NAME.skill"
  python3 - "$STAGE" "$NAME" "$OUT" <<'PY'
import os, sys, zipfile
stage, name, out = sys.argv[1:]
root = os.path.join(stage, name)
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for d, _, files in os.walk(root):
        for f in sorted(files):
            p = os.path.join(d, f)
            z.write(p, os.path.relpath(p, stage))
PY
  info "Packaged $OUT"
  echo "    Upload it in the Claude app to add the skill (it always includes the"
  echo "    committed word list; it includes your dictionary too if one was built;"
  echo "    keep a package with your dictionary to yourself — ASD copyright)."
fi

# --- 5. Report --------------------------------------------------------------------------
CHECK_DIR="$STAGE/$NAME"
[ "$INSTALL" = 1 ] && CHECK_DIR="$TARGET"
if [ -f "$CHECK_DIR/data/dictionary.json" ]; then
  info "Word checks: your dictionary (Issue 9, with meanings)"
elif [ -f "$CHECK_DIR/data/wordlist.json" ]; then
  info "Word checks: built-in word list (Issue 9, $("$PYTHON" - "$CHECK_DIR/data/wordlist.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
print(f"{len(d['approved'])} approved / {len(d['unapproved'])} unapproved words, no meanings)")
PY
) — build the full dictionary any time with --source"
else
  echo "warning: no word data — word checks are off. Re-run with" >&2
  echo "         --source /path/to/ASD-STE100-Issue-9.pdf (free from asd-europe.org)" >&2
fi
