#!/usr/bin/env bash
# Audit website/ and exit non-zero unless every page passes. Netlify runs this as its build
# command, so a non-zero exit stops the publish. Exit 1: low score. Exit 2: the audit broke.
set -uo pipefail
cd "$(dirname "$0")" || exit 2

CHROME="chrome-headless-shell@161.0.8219.4"

broken() {
  echo "LIGHTHOUSE AUDIT FAILED TO RUN: $1. This is not a low score. The deploy is blocked because the pages were not checked." >&2
  exit 2
}

npm ci --no-audit --no-fund || broken "npm could not install Lighthouse CI"

if [ -z "${CHROME_PATH:-}" ]; then
  CHROME_PATH=$(npx --no-install browsers install "$CHROME" --path "$PWD/.chrome" --format "{{path}}" | tail -n 1) ||
    broken "Chrome could not be downloaded"
fi
export CHROME_PATH
"$CHROME_PATH" --version || broken "Chrome could not start"

npx --no-install lhci collect --config=lighthouserc.cjs || broken "Lighthouse could not finish an audit"

# "lhci assert" passes when it finds no reports, and it leaves empty scores out of the median.
# So first check that all 3 runs of 3 pages are there with all 4 scores.
node -e '
  const reports = process.argv.slice(1).map(file => JSON.parse(require("fs").readFileSync(file, "utf8")));
  const complete = reports.filter(({ categories }) =>
    ["performance", "accessibility", "best-practices", "seo"].every(id => Number.isFinite(categories[id]?.score)));
  for (const { finalDisplayedUrl, categories, audits } of reports) {
    const ms = id => Math.round(audits[id]?.numericValue);
    console.log(new URL(finalDisplayedUrl).pathname, "performance", categories.performance?.score,
      "| first paint", ms("first-contentful-paint"), "ms | largest paint", ms("largest-contentful-paint"),
      "ms | speed index", ms("speed-index"), "ms | blocking", ms("total-blocking-time"), "ms");
  }
  console.log(`${complete.length} of 9 reports are complete.`);
  process.exit(reports.length === 9 && complete.length === 9 ? 0 : 1);
' .lighthouseci/lhr-*.json || broken "a report or a score is missing"

if ! npx --no-install lhci assert --config=lighthouserc.cjs; then
  echo "LIGHTHOUSE SCORE TOO LOW: a page has a median below 100. The deploy is blocked. The scores are listed above." >&2
  exit 1
fi
echo "Lighthouse: every page has a median of 100 in all four categories."
