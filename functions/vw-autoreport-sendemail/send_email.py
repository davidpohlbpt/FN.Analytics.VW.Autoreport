import base64
import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request

GRAPH_URL = "https://graph.microsoft.com/v1.0"
SMALL_FILE_LIMIT = 3 * 1024 * 1024  # Graph accepts inline attachments only below 3 MB
UPLOAD_CHUNK_SIZE = 3 * 1024 * 1024  # Microsoft recommends chunks below 4 MB
REQUEST_TIMEOUT = 60
MIN_REQUEST_SECONDS = 30
"""Time a retry needs at least; the Graph gateway answers within about 30 seconds."""
DELETE_TIMEOUT = 10
"""The draft clean-up runs after the deadline; the caller's reserve covers it."""

# Transient Graph/Exchange answers; status 0 = network error or timeout without a response
RETRY_STATUS = {0, 429, 500, 502, 503, 504}
MAX_ATTEMPTS = 3
BACKOFF_SECONDS = (5, 20)
MAX_RETRY_AFTER = 60
SEND_CHECK_DELAYS = (10, 20)
"""Waits before checking whether a draft whose /send had no clear answer was sent anyway."""

SENT, UNSENT, UNKNOWN = "sent", "unsent", "unknown"


class GraphError(RuntimeError):
    pass


def send_email(
    recipients: list[str],
    access_token: str,
    file: bytes,
    file_name: str,
    sender_user: str,
    email_html: str,
    subject: str,
    deadline: float | None = None,
):
    """Sends the report as a draft: create (small files inline), upload (large files), send.

    Every step retries transient errors. Unlike ``sendMail``, a draft has an id, so after an
    unclear /send (e.g. 504) the mailbox is checked before sending again; the draft is only
    sent again when Graph confirms it is still unsent, so a mail is never sent twice.
    ``deadline`` (``time.monotonic()``): no Graph call runs past it, so the caller keeps time
    for its own failure handling.
    """
    mailbox_url = f"{GRAPH_URL}/users/{urllib.parse.quote(sender_user, safe='@')}"
    message = {
        "subject": subject,
        "body": {
            "contentType": "HTML",
            "content": email_html,
        },
        "bccRecipients": [{"emailAddress": {"address": recipient}} for recipient in recipients],
    }
    if len(file) < SMALL_FILE_LIMIT:
        message["attachments"] = [
            {
                "@odata.type": "#microsoft.graph.fileAttachment",
                "name": file_name,
                "contentBytes": base64.b64encode(file).decode("utf-8"),
            }
        ]

    # A timed-out create can leave an unsent draft behind; it is never sent
    draft = _request("POST", f"{mailbox_url}/messages", 201, access_token, message, deadline=deadline)
    message_url = f"{mailbox_url}/messages/{urllib.parse.quote(draft['id'], safe='')}"
    try:
        if len(file) >= SMALL_FILE_LIMIT:
            upload_attachment(access_token, message_url, file, file_name, deadline)
        _send_draft(access_token, message_url, deadline)
    except Exception:
        _delete_draft(access_token, message_url)
        raise
    print("LOG: Email sent successfully!")


def upload_attachment(
    access_token: str, message_url: str, file: bytes, file_name: str, deadline: float | None = None
) -> None:
    session = _request(
        "POST",
        f"{message_url}/attachments/createUploadSession",
        201,
        access_token,
        {"AttachmentItem": {"attachmentType": "file", "name": file_name, "size": len(file)}},
        deadline=deadline,
    )
    upload_url = session["uploadUrl"]

    total = len(file)
    start, attempt = 0, 1
    while start < total:
        chunk = file[start:start + UPLOAD_CHUNK_SIZE]
        end = start + len(chunk) - 1
        # The upload URL contains its own temporary authorization, so no bearer token is sent
        status, content, headers = _call(
            "PUT",
            upload_url,
            {"Content-Type": "application/octet-stream", "Content-Range": f"bytes {start}-{end}/{total}"},
            chunk,
            deadline,
        )
        if status in (200, 201):
            start, attempt = end + 1, 1
            continue
        if not _may_retry(status, attempt, headers, deadline):
            raise GraphError(f"Attachment upload failed: {status} {content[:500]!r}")
        print(f"LOG: Attachment upload returned {status}, retry {attempt}/{MAX_ATTEMPTS - 1}")
        _wait(attempt, headers)
        attempt += 1
        # Resume where the session stands; the failed chunk may have arrived after all
        start = _next_upload_start(upload_url, start, total, deadline)


def _next_upload_start(upload_url: str, fallback: int, total: int, deadline: float | None) -> int:
    status, content, _ = _call("GET", upload_url, {}, None, deadline)
    if status != 200:
        return fallback
    ranges = _json(content).get("nextExpectedRanges")
    if ranges is None:
        return fallback
    if not ranges:
        return total
    return int(str(ranges[0]).split("-")[0])


def _send_draft(access_token: str, message_url: str, deadline: float | None) -> None:
    attempt = 1
    while True:
        status, content, headers = _call("POST", f"{message_url}/send", _auth(access_token), None, deadline)
        if status == 202:
            return
        error = f"{status} {content[:500]!r}"
        if status not in RETRY_STATUS:
            raise GraphError(f"Email sent failed: {error}")
        # 429 is a rejection; any other transient answer may hide a send that went through
        state = UNSENT if status == 429 else _draft_state(access_token, message_url, deadline)
        if state == SENT:
            print(f"LOG: Send returned {status}, but the draft was sent")
            return
        if state == UNKNOWN:
            raise GraphError(
                f"Email sent failed: {error}; unclear whether the mail went out, "
                "check the sender's Sent Items before resending"
            )
        if not _may_retry(status, attempt, headers, deadline):
            raise GraphError(f"Email sent failed: {error}")
        print(f"LOG: Send returned {status}, draft still unsent, retry {attempt}/{MAX_ATTEMPTS - 1}")
        _wait(attempt, headers)
        attempt += 1


def _draft_state(access_token: str, message_url: str, deadline: float | None) -> str:
    """SENT: the draft left the Drafts folder (404 for its id) or, with immutable ids, is no
    longer a draft. UNSENT only when every check confirmed ``isDraft = true``; anything
    unclear (errors, no time for all checks) is UNKNOWN, so the caller never resends blindly."""
    confirmed_unsent = True
    for delay in SEND_CHECK_DELAYS:
        if deadline is not None and time.monotonic() + delay + MIN_REQUEST_SECONDS > deadline:
            return UNKNOWN
        time.sleep(delay)
        status, content, _ = _call("GET", f"{message_url}?$select=isDraft", _auth(access_token), None, deadline)
        is_draft = _json(content).get("isDraft") if status == 200 else None
        if status == 404 or is_draft is False:
            return SENT
        confirmed_unsent = confirmed_unsent and is_draft is True
    return UNSENT if confirmed_unsent else UNKNOWN


def _delete_draft(access_token: str, message_url: str) -> None:
    try:
        status, content, _ = _open("DELETE", message_url, _auth(access_token), None, DELETE_TIMEOUT)
        if status not in (204, 404):
            print(f"LOG: Could not delete draft: {status} {content[:200]!r}")
    except Exception as e:
        print(f"LOG: Could not delete draft: {e}")


def _request(
    method: str,
    url: str,
    expected_status: int,
    access_token: str,
    body: dict | None = None,
    *,
    deadline: float | None = None,
) -> dict:
    headers = _auth(access_token)
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")

    attempt = 1
    while True:
        status, content, response_headers = _call(method, url, headers, data, deadline)
        if status == expected_status:
            return _json(content)
        if not _may_retry(status, attempt, response_headers, deadline):
            raise GraphError(f"Email sent failed: {status} {content[:500]!r}")
        print(f"LOG: Graph {method} returned {status}, retry {attempt}/{MAX_ATTEMPTS - 1}")
        _wait(attempt, response_headers)
        attempt += 1


def _may_retry(status: int, attempt: int, headers, deadline: float | None) -> bool:
    if status not in RETRY_STATUS or attempt >= MAX_ATTEMPTS:
        return False
    return deadline is None or time.monotonic() + _delay(attempt, headers) + MIN_REQUEST_SECONDS <= deadline


def _delay(attempt: int, headers) -> int:
    retry_after = next((str(v).strip() for k, v in (headers or {}).items() if k.lower() == "retry-after"), "")
    if retry_after.isdigit():
        return min(int(retry_after), MAX_RETRY_AFTER)
    return BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS)) - 1]


def _wait(attempt: int, headers) -> None:
    time.sleep(_delay(attempt, headers))


def _auth(access_token: str) -> dict:
    return {"Authorization": f"Bearer {access_token}"}


def _json(content: bytes) -> dict:
    try:
        parsed = json.loads(content) if content else {}
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _call(method: str, url: str, headers: dict, data: bytes | None, deadline: float | None):
    """``_open`` with a timeout that never runs past ``deadline``."""
    timeout = REQUEST_TIMEOUT
    if deadline is not None:
        remaining = deadline - time.monotonic()
        if remaining < 1:
            raise GraphError(f"Email sent failed: no time left before the Lambda timeout ({method})")
        timeout = min(timeout, remaining)
    return _open(method, url, headers, data, timeout)


def _open(method: str, url: str, headers: dict, data: bytes | None, timeout: float) -> tuple[int, bytes, dict]:
    """(status, body, headers); status 0 when no HTTP response arrived (timeout, network)."""
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers or {})
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError) as e:
        return 0, str(e).encode("utf-8"), {}