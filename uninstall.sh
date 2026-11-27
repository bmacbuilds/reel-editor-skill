#!/usr/bin/env bash
# Removes Reel Editor: only the skill folders our installer marked as ours. Nothing you made with it is ever touched.
set -euo pipefail
MARKER=".reeleditor-install"
COMMANDS="cut plan setup"   # written by scripts/sync.py from skill.json
removed=0
for base in reeleditor bmac-reeleditor; do
  for name in "$base" $(for s in $COMMANDS; do printf '%s-%s ' "$base" "$s"; done); do
    dir="$HOME/.claude/skills/$name"
    [ -e "$dir" ] || continue
    if [ -f "$dir/$MARKER" ]; then
      rm -rf "$dir"; removed=$((removed + 1))
    else
      printf 'Left %s alone: Reel Editor did not install it.\n' "$dir"
    fi
  done
done
if [ "$removed" -gt 0 ]; then printf 'Removed Reel Editor (%s skill folders).\n' "$removed"; else printf 'Reel Editor was not installed.\n'; fi
