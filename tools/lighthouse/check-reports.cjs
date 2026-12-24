// Print the timings in each Lighthouse report, and exit non-zero unless all 3 runs of
// 3 pages are there with all 4 scores.
const fs = require("node:fs");

const reports = process.argv
  .slice(2)
  .map((file) => JSON.parse(fs.readFileSync(file, "utf8")));
const complete = reports.filter(({ categories }) =>
  ["performance", "accessibility", "best-practices", "seo"].every((id) =>
    Number.isFinite(categories[id]?.score),
  ),
);
for (const { finalDisplayedUrl, categories, audits } of reports) {
  const ms = (id) => `${Math.round(audits[id]?.numericValue)} ms`;
  console.log(
    [
      `${new URL(finalDisplayedUrl).pathname} performance ${categories.performance?.score}`,
      `first paint ${ms("first-contentful-paint")}`,
      `largest paint ${ms("largest-contentful-paint")}`,
      `speed index ${ms("speed-index")}`,
      `blocking ${ms("total-blocking-time")}`,
    ].join(" | "),
  );
}
console.log(`${complete.length} of 9 reports are complete.`);
process.exit(reports.length === 9 && complete.length === 9 ? 0 : 1);
