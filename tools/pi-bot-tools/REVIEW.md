# Existing packages that were reviewed

Reviewed in December 2026 for Pi 1.11.0, from the published npm packages, by reading their
code. None of it was run, and none is copied here. The extensions use one function of Pi
itself, `createLocalBashOperations`, to start commands in the user's shell.

The approach of `pi-background`, waking the chat with `sendMessage` and `triggerTurn`, is
used here too. It is Pi's documented way to do this.

## Background commands

| Package                             | Licence | Network, telemetry | Processes and files                                                                                                              | Decision                                                                                                                                                                          |
| ----------------------------------- | ------- | ------------------ | -------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `pi-background` 0.4.19              | MIT     | None               | Starts commands through Pi. Logs in `/tmp/pi-bg`, with names that can be guessed, readable by others, of any size, never deleted | Rejected: the logs, processes that survive a crash or leave their group, a long prompt in each request, a replaced `bash` tool, and no signal to Orca that a job is still running |
| `@normful/pi-background-bash` 0.4.0 | MIT     | None               | Starts commands that can outlive Pi. Logs in `/tmp/pb`                                                                           | Rejected: it never wakes the chat                                                                                                                                                 |
| `pi-simple-background-tasks` 0.6.0  | ISC     | None               | Starts commands that outlive a crash by design. Writes to `~/.pi/agent/tasks`                                                    | Rejected: leftover processes, output of any size, and five tools with long descriptions                                                                                           |

## Web access

| Package                | Licence                     | Network, telemetry                                       | Processes and files                                                                                 | Decision                                                                                                                                                                                       |
| ---------------------- | --------------------------- | -------------------------------------------------------- | --------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `pi-web-search` 1.7.0  | MIT, without a licence file | The search of the bot's model provider, with its sign-in | None                                                                                                | Rejected: it depends on the model, is billed there, and reads pages only with Gemini or Ollama                                                                                                 |
| `pi-web-access` 0.49.0 | MIT                         | About 30 services. No telemetry found                    | Can run git, Python, SQLite and other programs, read browser cookies if allowed, and start a server | Rejected: 5.4 MB and 9 dependencies with far more access than needed. Its address check looks a name up a second time to connect, so the address can change, and it misses some special ranges |

## Integrity hashes

The npm `integrity` value of each package that was read:

```text
pi-background@0.4.19
sha512-rlCYjwShLsOoXyTxshk1dmAO9bCaglGK+nTLz5aOMjvnpkSFbMLkq6+cIK8HPMwqVuFgOZnJSwsss+33wXqz1A==
@normful/pi-background-bash@0.4.0
sha512-GZaXSRp3Wnb7Pu0n708XDohX7WCRvR3BacneZLeUNszZJY5UYd8Bi7J6q8ytrCemcE695KIvXe8kDPHiEBnhQA==
pi-simple-background-tasks@0.6.0
sha512-4Wm0J5PLo41JpFehbKeyl8s1EuEu2G3zlAwAnZ64xr4X/ZZGcJJLDsScFgx+znmjo7x/mNP+S4VhCUiBs6w8FA==
pi-web-search@1.7.0
sha512-VthBC7G6v4vkQMgL6atADMi6XjKjoQbI0QUvn76Ldhzv+ewCTlJEN7441PSiz7reDk5AyU8kZZabOQQVNfDXjg==
pi-web-access@0.49.0
sha512-MiE3NO5Rx/b9waOtHjKyutQH39aPVHnS6i5aR1qx38mKu4XiTGrGO3Ohq24eGMntwFCY2/qNsgsJtc5wNG/5Gw==
```

## Search services

Exa's hosted server is the only one found that works without an account under its
documented terms and gave reliable answers. The others, with prices as of December 2026:

| Service               | Price                                                         | Why not                                                          |
| --------------------- | ------------------------------------------------------------- | ---------------------------------------------------------------- |
| Exa API with a key    | From $4 per 1,000 searches, with $10 of free credit per month | Needs an account. The next step if the free limit is too low     |
| Brave Search API      | $5 per 1,000 searches, with $5 of free credit per month       | Needs an account                                                 |
| Parallel Search       | Free without an account for light use                         | Its docs ask for an account in production. A possible second one |
| TinyFish              | Free                                                          | Needs a key                                                      |
| DuckDuckGo HTML pages | Free                                                          | Blocks automated use often                                       |
