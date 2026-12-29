# EmailCheck MCP - 15-minute setup

Two routes. Route A needs no key; Route B adds the scored deep mode.

## Route A: free endpoint (no install, no key)

Point any MCP client that supports remote servers at `https://emailcheck-api.pages.dev/mcp`.

Or run locally with no key (free mode, rate-limited):

```bash
npx -y emailcheck-mcp
# or
python3 mcp_server.py
```

## Route B: deep mode with your RapidAPI key

1. Subscribe to EmailCheck on RapidAPI: https://rapidapi.com/binbin7418/api/emailcheck-email-verification-api
2. Copy your RapidAPI key.
3. Set it in the environment and start the server:

```bash
export EMAILCHECK_RAPIDAPI_KEY=<your key>
# Default gateway host: emailcheck-email-verification-api.p.rapidapi.com
# Override only if your subscription shows a different host:
# export EMAILCHECK_RAPIDAPI_HOST=<your host>
python3 mcp_server.py
```

## Add to an MCP client (stdio)

```json
{"mcpServers":{"emailcheck":{"command":"python3","args":["/path/to/emailcheck-mcp/mcp_server.py"],"env":{"EMAILCHECK_RAPIDAPI_KEY":"<your key>"}}}}
```

Omit `env` for free mode. Restart the client, then call `check_email` with `hello@newkwlab.com` as a smoke test.

## Verify your install

```bash
python3 tests/run_tests.py
```

Offline tests (localhost stubs, no external network, no key needed).

## Troubleshooting

- Result shows `mode: "free-fallback"`: the deep call failed (key, host or quota) and the free endpoint answered instead. Check the key and that the host matches your RapidAPI subscription.
- Domain-level checks only: mailbox existence is not probed (no SMTP check).
