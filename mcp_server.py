#!/usr/bin/env python3
"""EmailCheck - MCP server (stdio).

Exposes email verification through the Model Context Protocol over
stdio, so agents can check an address (or clean a list) before signup,
import or sending:

  check_email   {email: string}    -> one verdict
  check_emails  {emails: string[]} -> one verdict per address + summary

Checks are domain-level: syntax, domain typo suggestion
(gmial.com -> gmail.com), disposable/temporary domains, role accounts
(admin@, noreply@), free-provider flag and MX records. Mailbox
existence is NOT probed (no SMTP check), so a valid result means the
domain accepts mail and no risk signal fired - it does not confirm
the individual mailbox exists.

Implementation notes:
  * Pure Python standard library - no pip dependencies.
  * Default mode forwards each call to the hosted EmailCheck MCP
    endpoint (free trial, no API key, rate-limited to 20 calls/min/IP,
    max 50 addresses per call).
  * Deep mode: with EMAILCHECK_RAPIDAPI_KEY set, calls go to the
    hosted EmailCheck API on RapidAPI instead and return the full
    payload, including the 0-100 domain health score, verdict
    (valid / risky / invalid), domain age and catch-all risk signal.
    If the deep call fails, the tool falls back to the free endpoint
    and says so in the result - it never returns an empty shell.
  * Transport: newline-delimited JSON-RPC 2.0 on stdin/stdout, the
    standard MCP stdio framing. Handled methods: initialize, ping,
    tools/list, tools/call. Notifications are accepted silently.
"""

import json
import os
import sys
import urllib.error
import urllib.request

SERVER_NAME = "emailcheck"
SERVER_VERSION = '1.1.2'
DEFAULT_PROTOCOL_VERSION = "2024-11-05"

REMOTE_MCP_URL = os.environ.get(
    "EMAILCHECK_MCP_URL", "https://emailcheck-api.pages.dev/mcp"
)
RAPIDAPI_KEY = os.environ.get("EMAILCHECK_RAPIDAPI_KEY", "")
RAPIDAPI_HOST = os.environ.get(
    "EMAILCHECK_RAPIDAPI_HOST",
    "emailcheck-email-verification-api.p.rapidapi.com",
)
RAPIDAPI_BASE = os.environ.get(
    "EMAILCHECK_RAPIDAPI_BASE", "https://" + RAPIDAPI_HOST
)
HTTP_TIMEOUT = 20
MAX_BATCH = 50

TOOLS = [
    {
        "name": "check_email",
        "description": (
            "Verify one email address before signup or sending: syntax "
            "validation, domain typo suggestion (gmial.com -> "
            "gmail.com), disposable/temporary domain detection, role "
            "account detection (admin@, noreply@), free provider flag "
            "and MX record lookup. Use for: email validation, check if "
            "an email is disposable or fake-looking, signup form risk "
            "check. Domain-level checks only - does not verify mailbox "
            "existence or SMTP deliverability. Free, no API key needed; "
            "with EMAILCHECK_RAPIDAPI_KEY set it returns the deep "
            "payload with a 0-100 domain health score and verdict."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "email": {
                    "type": "string",
                    "description": "The email address to check.",
                },
            },
            "required": ["email"],
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": True},
    },
    {
        "name": "check_emails",
        "description": (
            "Verify an email list / clean a mailing list before import "
            "or a campaign: run the same checks as check_email on up "
            "to 50 addresses per call and return one verdict per "
            "address plus summary counts. Use for: email list "
            "cleaning, CSV import preflight, remove disposable and "
            "typo addresses before sending. Domain-level checks only; "
            "mailbox existence is not probed. Free, no API key needed; "
            "with EMAILCHECK_RAPIDAPI_KEY set each result carries the "
            "0-100 domain health score and verdict."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "emails": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": MAX_BATCH,
                    "description": (
                        "Email addresses to check (max %d per call)."
                        % MAX_BATCH
                    ),
                },
            },
            "required": ["emails"],
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": True},
    },
]


# ---------------------------------------------------------------------------
# Upstream calls
# ---------------------------------------------------------------------------

class UpstreamError(Exception):
    pass


def _post_json(url, payload, headers=None):
    body = json.dumps(payload).encode("utf-8")

    def attempt():
        req = urllib.request.Request(url, data=body, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("User-Agent", "emailcheck-mcp/" + SERVER_VERSION)
        for key, value in (headers or {}).items():
            req.add_header(key, value)
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            return resp.read()

    try:
        try:
            raw = attempt()
        except urllib.error.HTTPError:
            raise  # a real HTTP answer (incl. 429) is not retried
        except (urllib.error.URLError, OSError):
            raw = attempt()  # one internal retry on connection failure
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:300]
        except Exception:  # noqa: BLE001 - detail is best-effort
            pass
        raise UpstreamError(
            "upstream HTTP %d%s" % (exc.code, (": " + detail) if detail else "")
        )
    except (urllib.error.URLError, OSError) as exc:
        raise UpstreamError("upstream unreachable: %s" % exc)
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise UpstreamError("upstream returned non-JSON response")


def _remote_call(tool_name, arguments):
    """Forward to the hosted free MCP endpoint; return its result payload."""
    response = _post_json(
        REMOTE_MCP_URL,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        },
    )
    if not isinstance(response, dict) or "result" not in response:
        error = (response or {}).get("error") or {}
        raise UpstreamError(
            "remote endpoint error: %s" % (error.get("message") or response)
        )
    result = response["result"]
    payload = result.get("structuredContent")
    if not isinstance(payload, dict):
        # Fall back to parsing the text content block.
        for block in result.get("content") or []:
            if block.get("type") == "text":
                try:
                    payload = json.loads(block["text"])
                except (ValueError, KeyError):
                    payload = {"text": block.get("text", "")}
                break
    if not isinstance(payload, dict):
        raise UpstreamError("remote endpoint returned no structured result")
    if result.get("isError"):
        raise UpstreamError(str(payload.get("error") or payload))
    return payload


def _deep_call(tool_name, arguments):
    """Call the hosted API on RapidAPI; returns the full scored payload."""
    headers = {
        "X-RapidAPI-Key": RAPIDAPI_KEY,
        "X-RapidAPI-Host": RAPIDAPI_HOST,
    }
    if tool_name == "check_email":
        return _post_json(
            RAPIDAPI_BASE + "/validate",
            {"email": arguments["email"]},
            headers,
        )
    return _post_json(
        RAPIDAPI_BASE + "/validate/batch",
        {"emails": arguments["emails"]},
        headers,
    )


# ---------------------------------------------------------------------------
# Tool implementation
# ---------------------------------------------------------------------------

def _tool_result(payload, is_error=False):
    return {
        "content": [
            {"type": "text", "text": json.dumps(payload, ensure_ascii=False)}
        ],
        "structuredContent": payload,
        "isError": is_error,
    }


def _validate_arguments(name, arguments):
    """Return an error string, or None if the arguments are usable."""
    if name == "check_email":
        email = arguments.get("email")
        if not isinstance(email, str) or not email.strip():
            return "missing required argument: email (non-empty string)"
    elif name == "check_emails":
        emails = arguments.get("emails")
        if not isinstance(emails, list) or not emails:
            return "missing required argument: emails (non-empty array)"
        if len(emails) > MAX_BATCH:
            return (
                "too many addresses: %d (max %d per call)"
                % (len(emails), MAX_BATCH)
            )
        if not all(isinstance(e, str) for e in emails):
            return "emails must be an array of strings"
    return None


def call_tool(name, arguments):
    if not isinstance(arguments, dict):
        arguments = {}
    if name not in ("check_email", "check_emails"):
        return _tool_result({"error": "unknown tool: %s" % name}, is_error=True)
    problem = _validate_arguments(name, arguments)
    if problem:
        return _tool_result({"error": problem}, is_error=True)

    if RAPIDAPI_KEY:
        try:
            payload = _deep_call(name, arguments)
            if isinstance(payload, dict):
                payload = dict(payload)
                payload["mode"] = "deep"
            return _tool_result(payload)
        except UpstreamError as exc:
            deep_error = str(exc)
            try:
                payload = _remote_call(name, arguments)
            except UpstreamError as remote_exc:
                return _tool_result(
                    {
                        "error": (
                            "deep API failed (%s) and free endpoint "
                            "fallback failed (%s)" % (deep_error, remote_exc)
                        )
                    },
                    is_error=True,
                )
            payload = dict(payload)
            payload["mode"] = "free-fallback"
            payload["notes"] = (
                "deep API call failed (%s); result is from the free "
                "endpoint and has no 0-100 score" % deep_error
            )
            return _tool_result(payload)

    try:
        payload = _remote_call(name, arguments)
    except UpstreamError as exc:
        return _tool_result(
            {
                "error": str(exc),
                "hint": (
                    "free endpoint is rate-limited (20 calls/min/IP); "
                    "wait and retry, or set EMAILCHECK_RAPIDAPI_KEY "
                    "for the hosted API"
                ),
            },
            is_error=True,
        )
    payload = dict(payload)
    payload.setdefault("mode", "free")
    return _tool_result(payload)


# ---------------------------------------------------------------------------
# JSON-RPC plumbing
# ---------------------------------------------------------------------------

def handle(request):
    """Return the response object for one request, or None for notifications."""
    if not isinstance(request, dict):
        return None
    method = request.get("method")
    req_id = request.get("id")
    is_notification = req_id is None

    if method == "initialize":
        params = request.get("params") or {}
        result = {
            "protocolVersion": params.get("protocolVersion")
            or DEFAULT_PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            "instructions": (
                "Use check_email / check_emails to verify addresses "
                "before signup, import or sending: syntax, domain typo "
                "suggestion, disposable/temporary domains, role "
                "accounts, free-provider flag and MX records. "
                "Domain-level checks only; mailbox existence is not "
                "probed."
            ),
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        params = request.get("params") or {}
        result = call_tool(params.get("name"), params.get("arguments"))
    elif is_notification:
        return None  # notifications/initialized and friends: no reply
    else:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": "method not found: %s" % method},
        }
    if is_notification:
        return None
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def main():
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except ValueError:
            continue  # undecodable line: skip, never crash the server
        try:
            response = handle(request)
        except Exception as exc:  # noqa: BLE001 - report, never crash
            req_id = request.get("id") if isinstance(request, dict) else None
            if req_id is None:
                continue
            response = {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {
                    "code": -32603,
                    "message": "internal error: %s" % type(exc).__name__,
                },
            }
        if response is not None:
            out.write(json.dumps(response, ensure_ascii=False) + "\n")
            out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
