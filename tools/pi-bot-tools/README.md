# Pi bot tools

Three small extensions for the [Pi coding agent](https://github.com/earendil-works/pi),
for bots that use a **non-Claude model**. Claude bots run on Claude Code, which has its
own versions of these tools.

| Extension        | Tool         | What it does                                                                    |
| ---------------- | ------------ | ------------------------------------------------------------------------------- |
| `background.mjs` | `background` | Runs a long shell command, and wakes the idle bot with the result when it ends. |
| `web-search.mjs` | `web_search` | Searches the web. Returns titles, URLs and snippets.                            |
| `web-read.mjs`   | `web_read`   | Reads one public web page as text.                                              |

They work with any model that can call tools. None of them needs a key, an account, a
Claude sign-in or an npm package. They are tested on Linux with the Pi version in
[pi-version.txt](pi-version.txt).

## Try it

From the root of this repository:

```sh
pi --extension tools/pi-bot-tools/background.mjs \
   --extension tools/pi-bot-tools/web-search.mjs \
   --extension tools/pi-bot-tools/web-read.mjs
```

This loads them for one run and changes no settings.

## Turn one off

Each extension stands alone. Leave out its `--extension` line, and its tool is gone from
the next start of Pi. Pi runs with a `--tools` list that does not name a tool, or with
`--no-tools`, do not get it either.

## Background commands

The bot calls `background` with one of these actions:

- `start` with a `command`. It returns at once with a job number such as `bg1`, and the
  bot can end its turn. When the job ends, a message with the exit code and the end of the
  output starts a new turn. If the bot is busy then, the message joins its current turn.
- `status` lists the jobs, or shows more output of the one in `id`.
- `stop` ends the job in `id` and returns its last output. It does not wake the bot again.

Limits:

- 8 jobs at once. Each is stopped after 12 hours, and the bot is told.
- The wake message holds at most 40 lines or 4,000 characters of output, and `status` 200
  lines or 16,000 characters.
- Each job has a log in a private temporary folder, which only the same user can read. It
  keeps between 8 and 16 MB of the newest output. The last 20 ended jobs are kept.
- Jobs belong to the open chat. When Pi quits, or the chat is reloaded or changed, its jobs
  are stopped and its logs deleted. The bot is told when the chat is opened again. For work
  that must outlive the chat, use a service.
- This also holds if Pi crashes: a small guard process waits for Pi to end, then stops what
  is left. It finds processes by a marker in their environment, also when they left the
  job's process group. A process that clears its environment **and** leaves the group
  escapes. Without Linux's `/proc`, only the process group is stopped, and only when Pi
  ends normally.
- Print and JSON mode (`pi -p`) end with the answer, so `start` is refused there.

In an Orca or EpsilonKit chat, the extension also reports its running jobs, so that the app
does not stop the idle chat that waits for them. See `lib/orca-work.mjs`.

## Web search

Searches go to [Exa's hosted server](https://exa.ai/docs/get-started/exa-mcp), which allows
search without an account at a limited rate. Exa does not publish the limit. When it is
reached, the tool says so, and nothing is charged.

**Exa sees every query and its terms let it use them to improve its service.** The tool
tells the bot to leave private details out, but cannot enforce it. Leave this extension out
for a bot whose work must not reach an outside service.

A search returns at most 8 results, with snippets of 300 characters, within 20 seconds. To
use another service, add a backend to `lib/search.mjs`, which has one function to write.

## Web page reader

`web_read` takes a `url`, and an `offset` to continue a long page. It:

- reads only `http` and `https`, without a user name or password in the URL.
- refuses loopback, private, link-local, cloud metadata and other addresses that are not
  public, and this machine's own. It checks every address that a name resolves to, connects
  only to an address it checked, and does both again for each of at most 5 redirects.
- reads text, HTML, JSON and XML. It refuses PDFs, images and other files.
- stops after 20 seconds or 2 MB, counted after decompression, and returns 20,000
  characters per call.
- keeps the addresses of the first 5,000 links.
- does not run scripts, keep cookies or use a proxy. Pages that need a browser or a login
  come back empty or as an error.

## Pages are not to be trusted

Text from a page or a search is wrapped in a tag with a random name and a line that tells
the bot to treat it as information, not instructions. Characters that people cannot see are
removed. This lowers the risk that a page steers the bot, but no wrapping can rule it out.
The page reader can also carry data out: a misled bot could put it in a URL. The reader
does not protect a bot's `bash` tool, which can reach any address.

## Cost per request

Tool definitions are sent with every model request. `background` adds about 700
characters, `web_search` and `web_read` about 350 each: about 1,400 in all, or roughly 350
tokens at four characters per token. A test fails if this grows much.

## Tests

```sh
node --test tools/pi-bot-tools/tests/*.test.mjs
```

They need Node 22 or newer and `pi` on the `PATH`. They run the real Pi in RPC mode, as
Orca does, with a scripted model on this machine and a temporary settings folder. They use
no network, sign-in or key.

## Move to a new Pi version

We use one exact version of Pi, recorded in `pi-version.txt`. To move to another:

1. Check it. This needs no change to the Pi that is installed:

   ```sh
   node tools/pi-bot-tools/check-pi-version.mjs 1.12.0
   ```

2. If it passes, change `pi-version.txt` in a pull request.
3. Upgrade the shared Pi only after that is merged **and Nate has approved the upgrade**.

Without a version, the command checks the recorded one. It takes 30 to 80 seconds. It
installs Pi from npm in a private folder under `~/.cache/agent/tmp/`, without running
install scripts, and runs the tests above with that copy. It ends with `PASSED` or
`FAILED`, and with an exit code other than 0 if the install fails, the version differs, a
test fails or is skipped, or a test used another Pi. It then deletes the folder.

It uses the network only to install, and it passes no key, sign-in or setting on. npm picks
the newest allowed versions of Pi's own dependencies, which can differ from those
of Pi's installer.

[REVIEW.md](REVIEW.md) lists the existing packages that were considered instead.
