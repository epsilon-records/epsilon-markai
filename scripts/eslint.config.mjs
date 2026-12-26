// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2025-2026 Epsilon Records
import js from "@eslint/js";
import globals from "globals";

export default [
  js.configs.recommended,
  {
    linterOptions: { reportUnusedDisableDirectives: "error" },
    rules: { eqeqeq: "error", "no-var": "error", "prefer-const": "error" },
  },
  {
    files: ["website/**/*.js"],
    languageOptions: { sourceType: "script", globals: globals.browser },
    // The pages load these as classic scripts, which share their top-level names.
    rules: { "no-unused-vars": ["error", { vars: "local" }] },
  },
  {
    files: ["website/site.js"],
    // Each page loads its own examples.js first.
    languageOptions: { globals: { examples: "readonly" } },
  },
  {
    files: ["**/*.cjs", "vscode-extension/**/*.js"],
    languageOptions: { sourceType: "commonjs", globals: globals.node },
  },
  {
    files: ["tools/pi-bot-tools/**/*.mjs"],
    languageOptions: { globals: globals.node },
  },
];
