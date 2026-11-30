import importlib
import json
import sys
import types
from pathlib import Path

import pytest

FUNCTION_DIR = Path(__file__).resolve().parents[3] / "functions" / "vw-autoreport-sendemail"
MODULES = ("lambda_function", "send_email", "get_file", "get_token", "settings", "pyodbc")
BUCKET = "reports-bucket"
KEY = "reports/dev/VW_KPI_Report.pptx"


@pytest.fixture
def sendemail(monkeypatch):
    for name in MODULES:
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setitem(sys.modules, "pyodbc", types.SimpleNamespace(connect=None))
    monkeypatch.syspath_prepend(str(FUNCTION_DIR))
    modules = types.SimpleNamespace(
        lambda_function=importlib.import_module("lambda_function"),
        send_email=importlib.import_module("send_email"),
    )
    yield modules
    for name in MODULES:
        sys.modules.pop(name, None)


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, statement, params):
        self.connection.statements.append((statement, params))

    def close(self):
        pass


class FakeConnection:
    def __init__(self):
        self.statements = []
        self.commits = 0
        self.closed = False

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.commits += 1

    def close(self):
        self.closed = True


class FakeAws:
    def __init__(self):
        self.deleted = []
        self.alerts = []

    def client(self, service):
        return self

    def get_parameter(self, Name, WithDecryption):
        assert WithDecryption is True
        return {"Parameter": {"Value": Name.rsplit("/", 1)[1]}}

    def get_object(self, Bucket, Key):
        self.read = (Bucket, Key)
        return {"Body": types.SimpleNamespace(read=lambda: b"PK")}

    def delete_object(self, Bucket, Key):
        self.deleted.append((Bucket, Key))

    def publish(self, **message):
        self.alerts.append(message)
        return {"MessageId": "alert-1"}


@pytest.fixture
def handler(sendemail, monkeypatch):
    module = sendemail.lambda_function
    state = {"aws": FakeAws(), "connections": [], "sent": [], "send_error": None}

    def send_email(*args, deadline=None):
        if state["send_error"]:
            raise state["send_error"]
        state["sent"].append(args)
        state["deadline"] = deadline

    def get_pyodbc_connection(ssm_client, param, time_out):
        connection = FakeConnection()
        state["connections"].append(connection)
        return connection

    monkeypatch.setenv("ACCOUNT", "Prod")
    monkeypatch.setenv("REPORT_BUCKET", BUCKET)
    monkeypatch.setenv("REPORT_PREFIX", "reports")
    monkeypatch.setenv("REPORT_PARAM", "Database-Report")
    monkeypatch.setattr(module, "boto3", state["aws"])
    monkeypatch.setattr(module, "get_token", lambda tenant, client, secret: "token")
    monkeypatch.setattr(module, "send_email", send_email)
    monkeypatch.setattr(module, "get_pyodbc_connection", get_pyodbc_connection)
    return module, state


def _event(**extra):
    return {
        "run_id": "run-1",
        "brand": "Audi & <Test>",
        "recipient": "a@example.com",
        "recipient_id": 7,
        "bucket": BUCKET,
        "s3_key": KEY,
        "file_name": "VW_KPI_Report.pptx",
        "email_subject": "VW KPI Report Audi",
        **extra,
    }


def test_render_event_sends_report_updates_database_and_deletes_report(handler):
    module, state = handler

    assert module.lambda_handler(_event(), None)["statusCode"] == 200

    recipients, token, file, file_name, sender, html, subject = state["sent"][0]
    assert (recipients, token, file, file_name, sender, subject) == (
        ["a@example.com"], "token", b"PK", "VW_KPI_Report.pptx", "sender_email", "VW KPI Report Audi"
    )
    assert "Audi &amp; &lt;Test&gt;" in html
    assert "Lieber IDM-Nutzer" in html
    statements = state["connections"][0].statements
    assert "SET send_now = 0, last_report_time = " in statements[0][0]
    assert statements[0][0].endswith("WHERE id = ?")
    assert statements[0][1] == 7
    assert "WHERE recipient_id = ? AND run_id = ?" in statements[1][0]
    assert statements[1][1] == ["sent", None, 7, "run-1"]
    assert state["connections"][0].closed
    assert state["aws"].read == (BUCKET, KEY)
    assert state["aws"].deleted == [(BUCKET, KEY)]


def test_english_deck_gets_the_english_email(handler):
    module, state = handler

    module.lambda_handler(_event(language="EN"), None)

    html = state["sent"][0][5]
    assert "Dear IDM user" in html and "Lieber" not in html
    assert "Audi &amp; &lt;Test&gt;" in html


def test_send_failure_marks_run_failed_resets_send_now_and_keeps_report(handler):
    module, state = handler
    state["send_error"] = RuntimeError("Graph down")

    with pytest.raises(RuntimeError, match="Graph down"):
        module.lambda_handler(_event(), None)

    statements = state["connections"][0].statements
    assert len(statements) == 2
    assert "T_Control_Autoreport_Recipients] SET send_now = 0 WHERE" in statements[0][0]
    assert "last_report_time" not in statements[0][0]
    assert "T_Control_Autoreport_Runs" in statements[1][0]
    assert statements[1][1][:2] == ["failed", "Graph down"]
    assert state["aws"].deleted == []


@pytest.mark.parametrize("event", [_event(recipient=None), _event(recipient_id=None)])
def test_event_without_one_recipient_is_rejected_before_sending(handler, event):
    module, state = handler

    with pytest.raises(ValueError, match="exactly one recipient"):
        module.lambda_handler(event, None)

    assert state["sent"] == []
    assert state["aws"].deleted == []


@pytest.fixture
def graph(sendemail, monkeypatch):
    module = sendemail.send_email
    calls, responses, sleeps = [], [], []

    def fake_open(method, url, headers, data, timeout):
        calls.append({"method": method, "url": url, "headers": headers, "data": data, "timeout": timeout})
        status, body, *response_headers = responses.pop(0)
        content = json.dumps(body).encode("utf-8") if body is not None else b""
        return status, content, response_headers[0] if response_headers else {}

    monkeypatch.setattr(module, "_open", fake_open)
    monkeypatch.setattr(module.time, "sleep", sleeps.append)
    return module, calls, responses, sleeps


def _send(module, size, deadline=None):
    module.send_email(
        ["a@example.com"], "token", b"x" * size, "deck.pptx", "sender@example.com", "<p>Hi</p>", "Report",
        deadline=deadline,
    )


def _sends(calls):
    return [call for call in calls if call["url"].endswith("/send")]


def test_small_file_is_sent_as_draft_with_inline_attachment_and_bcc(graph):
    module, calls, responses, _ = graph
    responses += [(201, {"id": "draft-1"}), (202, None)]

    _send(module, 10)

    body = json.loads(calls[0]["data"])
    assert calls[0]["url"].endswith("/users/sender@example.com/messages")
    assert body["bccRecipients"] == [{"emailAddress": {"address": "a@example.com"}}]
    assert body["attachments"][0]["name"] == "deck.pptx"
    assert calls[1]["url"].endswith("/messages/draft-1/send")
    assert not any(call["url"].endswith("/sendMail") for call in calls)


def test_large_file_uses_draft_upload_session_and_send(graph):
    module, calls, responses, _ = graph
    size = module.UPLOAD_CHUNK_SIZE + 5
    responses += [
        (201, {"id": "draft-1"}),
        (201, {"uploadUrl": "https://outlook.office.com/upload"}),
        (200, {"nextExpectedRanges": [str(module.UPLOAD_CHUNK_SIZE)]}),
        (201, None),
        (202, None),
    ]

    _send(module, size)

    assert "attachments" not in json.loads(calls[0]["data"])
    uploads = [call for call in calls if call["method"] == "PUT"]
    assert [call["headers"]["Content-Range"] for call in uploads] == [
        f"bytes 0-{module.UPLOAD_CHUNK_SIZE - 1}/{size}",
        f"bytes {module.UPLOAD_CHUNK_SIZE}-{size - 1}/{size}",
    ]
    assert all("Authorization" not in call["headers"] for call in uploads)
    assert calls[-1]["url"].endswith("/messages/draft-1/send")


def test_failed_large_upload_deletes_draft_and_does_not_send(graph):
    module, calls, responses, _ = graph
    responses += [
        (201, {"id": "draft-1"}),
        (403, {"error": {"code": "ErrorAccessDenied"}}),
        (204, None),
    ]

    with pytest.raises(RuntimeError, match="403"):
        _send(module, module.SMALL_FILE_LIMIT)

    assert calls[-1]["method"] == "DELETE"
    assert _sends(calls) == []


def test_gateway_timeout_on_create_is_retried(graph):
    module, calls, responses, sleeps = graph
    responses += [(504, {"error": {"code": "UnknownError"}}), (201, {"id": "draft-1"}), (202, None)]

    _send(module, 10)

    assert [call["method"] for call in calls] == ["POST", "POST", "POST"]
    assert len(_sends(calls)) == 1
    assert sleeps == [module.BACKOFF_SECONDS[0]]


def test_unclear_send_is_not_repeated_when_the_draft_is_gone(graph):
    module, calls, responses, _ = graph
    responses += [(201, {"id": "draft-1"}), (504, None), (404, None)]

    _send(module, 10)

    assert len(_sends(calls)) == 1
    assert calls[-1]["method"] == "GET"


def test_unclear_send_is_not_repeated_when_the_message_is_no_draft_anymore(graph):
    module, calls, responses, _ = graph
    responses += [(201, {"id": "draft-1"}), (0, None), (200, {"isDraft": False})]

    _send(module, 10)

    assert len(_sends(calls)) == 1


def test_unclear_send_of_a_still_unsent_draft_is_repeated(graph):
    module, calls, responses, _ = graph
    still_draft = [(200, {"isDraft": True})] * len(module.SEND_CHECK_DELAYS)
    responses += [(201, {"id": "draft-1"}), (504, None), *still_draft, (202, None)]

    _send(module, 10)

    assert len(_sends(calls)) == 2
    assert not any(call["method"] == "DELETE" for call in calls)


def test_throttled_send_honours_retry_after_without_status_check(graph):
    module, calls, responses, sleeps = graph
    responses += [(201, {"id": "draft-1"}), (429, None, {"Retry-After": "7"}), (202, None)]

    _send(module, 10)

    assert [call["method"] for call in calls] == ["POST", "POST", "POST"]
    assert sleeps == [7]


def test_client_error_is_not_retried_and_the_draft_is_deleted(graph):
    module, calls, responses, sleeps = graph
    responses += [(201, {"id": "draft-1"}), (400, {"error": {"code": "ErrorInvalidRecipients"}}), (204, None)]

    with pytest.raises(RuntimeError, match="400"):
        _send(module, 10)

    assert len(_sends(calls)) == 1
    assert calls[-1]["method"] == "DELETE"
    assert sleeps == []


def test_send_gives_up_after_max_attempts_and_deletes_the_draft(graph):
    module, calls, responses, _ = graph
    still_draft = [(200, {"isDraft": True})] * len(module.SEND_CHECK_DELAYS)
    responses += [(201, {"id": "draft-1"})]
    responses += [(504, None), *still_draft] * module.MAX_ATTEMPTS
    responses += [(204, None)]

    with pytest.raises(RuntimeError, match="504"):
        _send(module, 10)

    assert len(_sends(calls)) == module.MAX_ATTEMPTS
    assert calls[-1]["method"] == "DELETE"


def test_no_retry_and_capped_timeout_when_the_deadline_is_near(graph):
    module, calls, responses, sleeps = graph
    responses += [(504, None)]

    with pytest.raises(RuntimeError, match="504"):
        _send(module, 10, deadline=module.time.monotonic() + 20)

    assert len(calls) == 1
    assert calls[0]["timeout"] <= 20
    assert sleeps == []


def test_no_graph_call_starts_after_the_deadline(graph):
    module, calls, responses, _ = graph

    with pytest.raises(RuntimeError, match="no time left"):
        _send(module, 10, deadline=module.time.monotonic() - 1)

    assert calls == []


def test_unclear_send_with_unclear_status_check_is_not_repeated(graph):
    module, calls, responses, _ = graph
    responses += [(201, {"id": "draft-1"}), (504, None), (200, {"isDraft": True}), (503, None), (204, None)]

    with pytest.raises(RuntimeError, match="Sent Items"):
        _send(module, 10)

    assert len(_sends(calls)) == 1
    assert calls[-1]["method"] == "DELETE"
    assert calls[-1]["timeout"] == module.DELETE_TIMEOUT


def test_unclear_send_without_time_for_the_status_check_is_not_repeated(graph):
    module, calls, responses, sleeps = graph
    responses += [(201, {"id": "draft-1"}), (504, None), (204, None)]
    # Enough time for a retry (backoff + request), too little for the first status check
    deadline = module.time.monotonic() + module.BACKOFF_SECONDS[0] + module.MIN_REQUEST_SECONDS + 1

    with pytest.raises(RuntimeError, match="Sent Items"):
        _send(module, 10, deadline=deadline)

    assert len(_sends(calls)) == 1
    assert sleeps == []


def test_failed_chunk_resumes_where_the_upload_session_stands(graph):
    module, calls, responses, _ = graph
    size = module.UPLOAD_CHUNK_SIZE + 5
    responses += [
        (201, {"id": "draft-1"}),
        (201, {"uploadUrl": "https://outlook.office.com/upload"}),
        (200, {"nextExpectedRanges": [f"{module.UPLOAD_CHUNK_SIZE}-"]}),
        (503, None),
        (200, {"nextExpectedRanges": [f"{module.UPLOAD_CHUNK_SIZE}-"]}),
        (201, None),
        (202, None),
    ]

    _send(module, size)

    uploads = [call["headers"]["Content-Range"] for call in calls if call["method"] == "PUT"]
    second = f"bytes {module.UPLOAD_CHUNK_SIZE}-{size - 1}/{size}"
    assert uploads == [f"bytes 0-{module.UPLOAD_CHUNK_SIZE - 1}/{size}", second, second]
    assert len(_sends(calls)) == 1


def test_handler_passes_a_deadline_before_the_lambda_timeout(handler):
    module, state = handler
    context = types.SimpleNamespace(get_remaining_time_in_millis=lambda: 300_000)

    before = module.time.monotonic()
    module.lambda_handler(_event(), context)

    assert before + 300 - module.CLEANUP_RESERVE_SECONDS <= state["deadline"] <= before + 300


def test_send_failure_alert_names_recipient_and_error(handler):
    module, state = handler
    state["send_error"] = RuntimeError("Email sent failed: 504")

    with pytest.raises(RuntimeError):
        module.lambda_handler(_event(), None)

    alert = state["aws"].alerts[0]
    assert alert["Subject"] == "VW Autoreport: email send failed"
    assert "recipient id 7" in alert["Message"] and "504" in alert["Message"]