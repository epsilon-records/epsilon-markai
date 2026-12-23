// Lighthouse CI settings for the deploy gate. run.sh runs this on every Netlify deploy.
//
// Each page is audited 3 times. For every category, Lighthouse CI sorts the 3 scores and
// compares the middle one with minScore. One slow run therefore cannot block a deploy, but
// two can. Scores are fractions, so 1 means 100 and a median of 0.99 blocks.
const median100 = ["error", { minScore: 1, aggregationMethod: "median" }];

module.exports = {
  ci: {
    collect: {
      staticDistDir: "../../website",
      url: ["/", "/nl/", "/de/"],
      numberOfRuns: 3,
      settings: {
        onlyCategories: [
          "performance",
          "accessibility",
          "best-practices",
          "seo",
        ],
        chromeFlags: "--no-sandbox --disable-dev-shm-usage",
      },
    },
    assert: {
      // Print the scores of passing pages in the deploy log too.
      includePassedAssertions: true,
      assertions: {
        "categories:performance": median100,
        "categories:accessibility": median100,
        "categories:best-practices": median100,
        "categories:seo": median100,
      },
    },
  },
};
