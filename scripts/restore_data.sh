#!/usr/bin/env bash
# Restore data/ and reports/ from the `data` branch if it exists (first run starts empty).
set -euo pipefail
REMOTE="${REMOTE:-origin}"
if git fetch --quiet "$REMOTE" data 2>/dev/null; then
  git checkout FETCH_HEAD -- data reports
  git reset --quiet data reports 2>/dev/null || true
  echo "Restored history from branch 'data'."
else
  echo "No 'data' branch yet: starting fresh."
fi
