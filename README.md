> **Bulk Email Checker:** https://newkwlab.com/email/bulk-email-checker/ · **RapidAPI:** https://rapidapi.com/binbin7418/api/emailcheck-email-validation-api?utm_source=github&utm_medium=readme&utm_campaign=emailcheck_mcp

# EmailCheck — Bulk Email Risk Score for Agents

**Verify an email address before signup, import or sending** — syntax,
domain typo suggestion (`gmial.com` → `gmail.com`), disposable/temporary
domain detection, role account detection (`admin@`, `noreply@`),
free-provider flag and MX record lookup, exposed to agents as a
Model Context Protocol (MCP) server.

Pure Python standard library — no dependencies, nothing to pip install.
Free to use with no API key; an optional deep mode returns the full
scored payload (see "The 0-100 score" below).

Checks are **domain-level only**: mailbox existence is not probed (no
SMTP check), so a valid result means the domain accepts mail and no
risk signal fired — it does not confirm the individual mailbox exists.

## MCP server

`mcp_server.py` speaks MCP over stdio (JSON-RPC, protocol version
2024-11-05) using only the Python standard library — no MCP SDK
required. It exposes two tools:

| Tool | Input | Output |
|---|---|---|
| `check_email` | `{ "email": "someone@gmial.com" }` | `{ email, format_valid, issues, suggestion, disposable, role_account, free_provider, mx, status, mode }` — `status` is `ok` / `warning` / `invalid` |
| `check_emails` | `{ "emails": ["a@gmail.com", ...] }` (max 50) | one verdict per address in submission order, plus summary counts |

Install with npx (no clone):

```bash
npx -y emailcheck-mcp
```

Or run it directly:

```bash
python3 mcp_server.py
```

Or with Docker (a `Dockerfile` is included, `python:3.12-slim`, no installs):

```bash
docker build -t emailcheck-mcp .
docker run -i emailcheck-mcp
```

Add it to any MCP client (e.g. Claude Desktop `claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "emailcheck": {
      "command": "python3",
      "args": ["/path/to/emailcheck-mcp/mcp_server.py"]
    }
  }
}
```

No install at all? The same two tools are hosted as a remote MCP
endpoint (free trial, no key, 20 calls/minute/IP):

```
https://emailcheck-api.pages.dev/mcp
```

See [SETUP.md](SETUP.md) for the 15-minute setup, both routes.

## The 0-100 score

In deep mode (below), every address also returns a **domain health
score from 0 to 100 — higher is healthier** — plus a `verdict` of
`valid`, `risky` or `invalid`. Read them together: the verdict is the
decision field, the score shows how much headroom the address has, and
`signals` names exactly what was deducted. Deductions come from risk
signals such as a disposable domain, a role account, a likely domain

typo, missing or Null MX records, a young domain, or catch-all risk
(the domain's mail setup makes a catch-all configuration possible, so
without SMTP probing the mailbox cannot be confirmed either way).

Real examples from the hosted API:

| Address | Score | Verdict | Signals |
|---|---|---|---|
| `someone@gmail.com` | 100 | valid | — |
| `noreply@gmail.com` | 90 | valid | `role_account` |
| `admin@mailinator.com` | 40 | invalid | `disposable_domain`, `role_account`, `catch_all_possible` |
| `someone@example.com` | 40 | invalid | `null_mx` |
| `user@nonexistent-domain-xyz123.com` | 15 | invalid | `domain_not_found`, `no_mx_records` |
| `bad@@x` | 0 | invalid | `syntax_invalid` |

How to act on the result:

- **invalid** — a clear failure (bad syntax, no such domain, no MX,
  Null MX, disposable). Ask the user to correct it; do not send, and
  do not silently delete the address from a list without telling
  anyone — a typo suggestion, when present, is usually the fix.
- **risky** — the domain accepts mail but carries risk signals.
  Decide by context: fine for a newsletter double opt-in, worth a
  second look before a password-reset or billing email.
- **valid** — format and domain checks passed. That is all it
  promises: the mailbox itself was not probed.

The deep payload also includes `checks` (syntax, domain exists, MX
found, Null MX, implicit MX, disposable, role, free provider),
`mxRecords`, `suggestion`, `domainAgeDays` (via RDAP) and
`catchAllRisk` (`low` / `possible` / `unknown` — a risk signal from
MX/provider patterns, not a probing conclusion).

## Deep mode (hosted API)

```bash
export EMAILCHECK_RAPIDAPI_KEY=your_key_here
python3 mcp_server.py
```

With a key set, both tools call the hosted EmailCheck API on RapidAPI
(`POST /validate`, `POST /validate/batch`) and return the full scored
payload described above. Without a key, calls go to the free hosted
MCP endpoint and return the unscored verdict (`status`, `issues`,
`suggestion`, MX).

| Env var | Default | Meaning |
|---|---|---|
| `EMAILCHECK_RAPIDAPI_KEY` | *(unset = free mode)* | Your RapidAPI key for the EmailCheck listing |
| `EMAILCHECK_RAPIDAPI_HOST` | `emailcheck-email-verification-api.p.rapidapi.com` | Gateway host; override if yours differs |
| `EMAILCHECK_RAPIDAPI_BASE` | `https://<host>` | Full API base URL override |
| `EMAILCHECK_MCP_URL` | `https://emailcheck-api.pages.dev/mcp` | Free endpoint override |

If the deep call fails, the tool falls back to the free endpoint and
says so in the result (`mode: "free-fallback"` with a note) — it never
returns an empty shell.

Get a key on RapidAPI — the hosted API is the
[EmailCheck listing by NewKwLab](https://rapidapi.com/binbin7418/api/emailcheck-email-validation-api?utm_source=github&utm_medium=referral&utm_campaign=20261225-emailcheck-mcp),
free tier 100 requests/month. Product page: https://newkwlab.com/email/bulk-email-checker/

## Benchmark evidence

The verifier was measured on a published benchmark of 200 synthetic
addresses (160/200 correct verdicts), archived as a citable dataset:

- DOI: [10.6084/m9.figshare.35465158](https://doi.org/10.6084/m9.figshare.35465158)

## Tests

```bash
python3 tests/run_tests.py
```

Runs the MCP server against a localhost stub of both upstreams (no
external network): initialize / tools/list / tools/call for both
tools, bad input, oversized batch, unknown tool, deep-mode scored
payload, and deep-failure fallback.

## Limits, stated plainly

- Domain-level checks only — no SMTP probing, so mailbox existence
  and deliverability to a specific inbox are never claimed.
- Free mode is rate-limited (20 calls/minute/IP, max 50 addresses per
  call) and meant for trial and light use; use deep mode for volume.
  The hosted API's batch endpoint accepts up to 100 addresses per call
  when called directly.
- Catch-all risk is inferred from MX/provider patterns, not probed;
  treat `possible` as "cannot confirm", not as a verdict on its own.

## License

MIT
 · **API.market:** https://api.market/store/visionwell/emailcheck
