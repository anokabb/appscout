#!/usr/bin/env bash
# Publish data/ and reports/ as a single-commit orphan branch `data`, force-pushed each run.
# History of the binary database is intentionally not kept, so the repo does not grow.
set -euo pipefail
REMOTE="${REMOTE:-origin}"
tmp="$(mktemp -d)"
cp -R data reports "$tmp"/
git checkout --quiet --orphan data-publish
git rm -rf --quiet --cached . >/dev/null 2>&1 || true
git clean -fdxq
mkdir -p data reports
cp -R "$tmp"/data/. data/
cp -R "$tmp"/reports/. reports/
git add -f data reports
git -c user.name="${GIT_AUTHOR_NAME:-appscout-bot}" -c user.email="${GIT_AUTHOR_EMAIL:-appscout-bot@users.noreply.github.com}" \
  commit --quiet -m "appscout data $(date -u +%F)"
git push --force "$REMOTE" data-publish:data
