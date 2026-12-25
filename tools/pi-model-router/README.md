# Claude model router for Pi

A [Pi](https://pi.dev) extension that adds one model, `claude-router/auto`. For each
message it picks the smallest Claude model that fits. It only uses the Claude
subscription sign-in. No bot uses it unless someone selects it.

## Try it

You need Pi 1.11.0 and an Anthropic sign-in (`/login`, then Anthropic Claude Pro/Max).

```sh
pi -e tools/pi-model-router/index.mjs --model claude-router/auto
```

This changes no settings. In a script, close the input, or `pi -p` waits forever:

```sh
timeout 120 pi -p -e tools/pi-model-router/index.mjs --model claude-router/auto \
  "Summarize notes.md" </dev/null
```

## How it decides

| Model               | Gets                                                                                 |
| ------------------- | ------------------------------------------------------------------------------------ |
| Haiku 5.5           | Notices, status mail, short lookups, filing, summaries                               |
| Sonnet 5.6          | Everyday work: translating, explaining, editing a page or a list                     |
| Opus 5.6 low effort | Hard code, security, money, deleting, merging, work on systems, and anything unclear |

- **Words, not a model call.** It looks for words in what the user wrote. One risky word
  is enough for Opus. "Fix", "add" or "change" only count as everyday work with a harmless
  object, such as a page. A message that matches nothing goes to Opus.
- **Once per message.** The tool steps that follow keep the model. A message sent while a
  task is running can move the model up, not down.
- **Up on failure.** A failed request, or three failed tool calls in a row, moves up one
  model. After four failed requests in a row it stops with an error.
- **The cost of switching.** Each model has its own prompt cache. The router estimates the
  next message's list price on every model that is large enough, with what each still has
  cached, and takes the cheapest. In a chat that Opus has cached, this means:
  - Opus to Sonnet does not pay above about 2,000 tokens, so everyday work stays on Opus.
  - Opus to Haiku pays up to 100,000 tokens. Above that, Haiku costs five times as much.
  - This can only pick a larger model than the message needs, never a smaller one.
- **Compaction summaries** go to Opus, because they carry the whole chat.

## Credentials

Every request checks the sign-in first. The router stops with an error if there is none,
if it is an API key, or if `models.json` sends Anthropic requests to another address or
replaces the sign-in with a header. It has no other provider to fall back to.

With this model selected, Pi does not use `--api-key` for Anthropic. The subscription
sign-in stays in use.

## Log

Set `CLAUDE_ROUTER_LOG` to a file to get one JSON line per decision and per answer, with
the rule, the model and the token counts. It never contains message text or credentials.

## Adjust the rules

Everything is in [rules.mjs](rules.mjs): the models, the words, and the limits. Add a word
to `RISKY` when something should have gone to Opus. Add a message to the tests with each
change, then run them. They need no network, no sign-in and no Pi:

```sh
cd tools/pi-model-router && node --test
```

## Turn it off

Select another model, with `/model` or `--model anthropic/claude-opus-5-6`, or start Pi
without `-e`. Without the extension, `--model claude-router/auto` is an error. Pi does not
quietly start another model. A resumed session continues on the Claude model that
answered last.

A bot on a fixed model is never affected, even with the extension loaded.

## Limits

- It reads the new message only. It does not see that a file or an earlier message makes
  a harmless-looking request risky.
- The words are English. Other languages go to Opus.
- It assumes that a cache lasts five minutes, or an hour with `PI_CACHE_RETENTION=long`.
  Pi can keep a cache warm for longer in an interactive session. A switch after such a
  pause can cost more than the router expects.
