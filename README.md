# MarkAI Project

_AI Instruction Markup, inspired by Markdown and Built for Automation_

**MarkAI** is a revolutionary tool that transforms mundane documentation into dynamic, interactive workflows — marrying the clarity of Markdown with the power of AI automation. Whether you're a developer, technical writer, or automation enthusiast, MarkAI turns static documents into engines of productivity and creativity.

> **"Transform your words into action with MarkAI — where every line of text becomes a spark for innovation!"**

---

## Table of Contents

- [Overview](#overview)
- [Why MarkAI?](#why-markai)
- [Features](#features)
- [Getting Started](#getting-started)
- [Repository Structure](#repository-structure)
- [Contributing](#contributing)
- [License](#license)
- [Acknowledgements & Contact](#acknowledgements--contact)

---

## Overview

MarkAI leverages lightweight AI directives embedded in Markdown documents to empower:

- **Automated Synchronization:** Seamlessly update and synchronize repository data.
- **Immutable Command Definitions:** Maintain secure, auditable configurations.
- **Preemptive Execution:** Run critical tasks automatically with priority.
- **Elegant Integrations:** Enjoy smooth workflows via both a VSCode extension and CLI tools.

Inside this repository, you'll find:

- **Specification Files:**
  - [MarkAI v1.0 Specification](./MARKAI_V1.0.md)
  - [MarkAI v1.1 Specification](./MARKAI_V1.1.md)
- **VSCode Extension:**
  - Located in the `vscode-extension/` directory, this extension provides a rich interactive experience for command execution and checkpointing.
- **CLI Tools & Reference Implementation:**
  - Residing under `tools/ma/`, including our core engine, plugin management system, and comprehensive tests.

---

## Why MarkAI?

Imagine turning your plain text into a powerhouse of automation. Here's why MarkAI stands out:

- **Intuitive & Readable:** Write commands directly within your Markdown without sacrificing legibility.
- **Secure by Design:** Use flags like `locked="true"` to safeguard your critical operations.
- **Innovative Automation:** Enable dynamic workflows that respond to changes in real time.
- **Future-Proof Architecture:** Easily extend functionality through a versatile plugin system.

MarkAI isn't just a tool—it's a new mindset that transforms how you document, collaborate, and execute commands. It's perfect for:

- **Developers** looking for efficient automation solutions.
- **Technical Writers** who crave enriched and interactive documentation.
- **Teams** striving for consistent, error-free processes.
- **Automation Enthusiasts** eager to harness the intersection of text and intelligent execution.

---

## Features

- **AI Instructions:** Embed machine-executable commands directly in your documents using the `@ai:` tag.
- **Immutable and Secure:** Safeguard operations with secure flags, ensuring your commands are always trusted.
- **Remote & Local Execution:** Whether operating on your machine or via remote APIs, MarkAI handles it all.
- **Extensibility:** Expand or tailor functionalities effortlessly through our built-in plugin architecture.
- **Real-Time Sync:** Automatically keep your automation workflows fresh and up-to-date.

---

## 🚀 Getting Started

Follow these simple steps to unlock the power of MarkAI:

1. **Clone the Repository:**

   ```bash
   git clone https://github.com/epsilon-records/markai.git
   cd markai
   ```

2. **Install Dependencies:**
   - **For the CLI Tool (using Poetry):**
     ```bash
     cd tools/ma
     poetry install
     ```
   - **For the VSCode Extension:**
     Open the `vscode-extension` folder in VSCode and run:
     ```bash
     npm install
     ```

3. **Usage:**
   - **Command-Line Tool:**  
     Execute commands via:
     ```bash
     poetry run ma [command]
     ```
   - **VSCode Extension:**  
     Access interactive commands by opening the Command Palette (Ctrl+Shift+P or Cmd+Shift+P) and selecting **MarkAI: Checkpoint**.

---

## Repository Structure

_MarkAI is designed for clarity, efficiency, and scalability. Here's a quick glance at the repository layout:_

- `README.md` - This engaging introduction to MarkAI.
- `MARKAI_V1.0.md` & `MARKAI_V1.1.md` - Detailed specification documents.
- `vscode-extension/` - The VSCode extension directory for interactive experiences.
- `tools/ma/` - CLI tools, the core engine, the plugin management system, and tests.
- `tools/markai_crawler/` - A daily crawler that carries out allowed instructions through pull requests. See its [README](tools/markai_crawler/README.md).
- `tools/pi-bot-tools/` - Background commands and web access for bots that run on Pi. See its [README](tools/pi-bot-tools/README.md).

---

## Contributing

Your creativity and passion are what drive MarkAI forward! Contributions are welcome:

- **Follow the Coding Standards:** Ensure consistency and clarity throughout the project.
- **Open an Issue:** For any major enhancements or changes, start a discussion first.
- **Submit Pull Requests:** Please include tests and documentation updates with your contributions.

Let's collaborate to push the boundaries of automated documentation and AI-driven workflows!

---

## License

Copyright (C) 2025-2026 Epsilon Records.

MarkAI is free software, licensed under the [GNU Affero General Public License, version 3 or later](./LICENSE) (`AGPL-3.0-or-later`). If you run a changed version as a network service, you must offer its users the source of your version.

Copies released before 26 December 2026 were published under the MIT License and keep those terms.

---

## Acknowledgements & Contact

**MarkAI** is brought to you with passion by Nathaniel J. Houk and a vibrant community of contributors.

Special thanks to [John Gruber](https://daringfireball.net/), the visionary behind Markdown, whose work continues to inspire innovation and collaboration.

- **GitHub:** [epsilon-records/markai](https://github.com/epsilon-records/markai)
- **Twitter:** [@natehouk](https://twitter.com/natehouk)
- **Email:** [contact@example.com](mailto:contact@example.com)

Embrace the future of documentation. Embrace automation. Embrace **MarkAI**!

**© 2025 Nathaniel J. Houk**

## Website

The static site for `markai.tools` lives in [website/](website/). Serve that
directory as the document root. The generated files are committed,
so there is no build step or external runtime.

Preview at [http://127.0.0.1:8000/](http://127.0.0.1:8000/) with
`python3 -m http.server 8000 --bind 127.0.0.1 --directory website`.

The examples display snapshots from the reference parser. After editing the
examples or parser, run `python3 tools/site_examples.py` and review the diff
in `website/examples.js` and its `nl/` and `de/` copies. The generator does not
execute instructions.

The pages are published in English at `/`, Dutch at `/nl/` and German at `/de/`.
Edit the text in `tools/site/messages/` or the templates in `tools/site/`, run
`python3 tools/site_pages.py` and `python3 tools/site_examples.py`, and commit the
output. Do not edit the generated HTML or `sitemap.xml` by hand. `website/lang.js`
saves the visitor's choice as `eps_lang` in a cookie and `localStorage`, and picks a language on `/`.

Netlify reads response headers from `website/_headers`. The content security
policy blocks inline scripts and styles, so keep both in separate files. The
Python tests check the page metadata, crawler files and headers.

Every Netlify deploy, previews included, first runs `tools/lighthouse/run.sh`. It audits
`/`, `/nl/` and `/de/` three times each with Lighthouse's mobile settings and blocks the
deploy unless the median is 100 for performance, accessibility, best practices and SEO.
The log says `LIGHTHOUSE SCORE TOO LOW` for a low score and `LIGHTHOUSE AUDIT FAILED TO RUN`
if the audit itself broke, which also blocks. Run the script locally with Node.js 22.19 or
later; set `CHROME_PATH` to use your own Chrome. The audit serves `website/` without
`website/_headers`.

`website/humans.txt` credits the team and lists what the site is built with.
Update its date when the site changes.
