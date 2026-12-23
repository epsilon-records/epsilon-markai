# MarkAI instructions for this repository

The [MarkAI crawler](tools/markai_crawler/README.md) reads the instruction below from `main`
and proposes documentation updates as pull requests. It cannot edit this file.

@ai:def /update_docs locked="true"
@ai:end
@ai: /update_docs paths="README.md, tools/ma/README.md, vscode-extension/README.md, docs/**/*.md" purpose="Keep these documents accurate and complete for the code in this repository."
