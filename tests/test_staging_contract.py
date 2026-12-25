import pytest

from scripts.staging import WORKFLOW, admit, private_file, validate_run


@pytest.fixture
def candidate():
    repository = "example/modora"
    revision = "a" * 40
    workflow = {"id": 12, "path": WORKFLOW}
    record = {
        "id": 34,
        "workflow_id": 12,
        "repository": {"full_name": repository},
        "event": "push",
        "head_branch": "main",
        "head_sha": revision,
        "status": "completed",
        "conclusion": "success",
        "run_attempt": 2,
    }
    return repository, revision, "34", workflow, record


def test_valid_candidate(candidate):
    validate_run(*candidate)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("id", 35),
        ("workflow_id", 13),
        ("repository", {"full_name": "other/modora"}),
        ("event", "pull_request"),
        ("head_branch", "other"),
        ("head_sha", "b" * 40),
        ("status", "in_progress"),
        ("conclusion", "cancelled"),
        ("run_attempt", 0),
    ],
)
def test_rejects_mismatched_or_incomplete_run(candidate, field, value):
    candidate[-1][field] = value
    with pytest.raises(ValueError):
        validate_run(*candidate)


def test_rejects_wrong_workflow_path(candidate):
    candidate[-2]["path"] = ".github/workflows/other.yml"
    with pytest.raises(ValueError):
        validate_run(*candidate)


def test_rejects_invalid_input_before_network():
    with pytest.raises(ValueError):
        admit({"repository": "../wrong"}, "a" * 40, "34")
    with pytest.raises(ValueError):
        admit({"repository": "example/modora"}, "short", "34")
    with pytest.raises(ValueError):
        admit({"repository": "example/modora"}, "a" * 40, "0")


def test_private_file_requires_restricted_permissions(tmp_path):
    path = tmp_path / "reviewers"
    path.write_text("synthetic")
    path.chmod(0o644)
    with pytest.raises(ValueError):
        private_file(path)
    path.chmod(0o600)
    assert private_file(path) == path.resolve()


def test_registration_probe_requires_reviewer_and_checks_disabled_mail(monkeypatch):
    import urllib.error
    import urllib.request

    from scripts.staging import registration_probe

    calls = []

    def respond(request, timeout):
        calls.append(request)
        status = 503 if request.has_header("Authorization") else 401
        raise urllib.error.HTTPError(request.full_url, status, "synthetic", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", respond)
    registration_probe("http://127.0.0.1:1234", "reviewer", "synthetic")
    assert len(calls) == 2
    assert not calls[0].has_header("Authorization")
    assert calls[1].has_header("Authorization")
    assert calls[1].get_header("Origin") == "http://127.0.0.1:1234"


def test_workspace_proxy_preserves_private_boundary():
    from pathlib import Path

    config = Path("deploy/staging/nginx.conf").read_text()
    for path in (
        "/v1/workspaces",
        "/v1/workspaces/owned",
        "/v1/workspaces/current",
        "/v1/api_credentials",
    ):
        block = config.split(f"location = {path} {{", 1)[1].split("}", 1)[0]
        for directive in (
            "proxy_pass http://web:8000;",
            'proxy_set_header Authorization "";',
            'proxy_set_header Forwarded "";',
            'proxy_set_header X-Forwarded-For "";',
            'proxy_set_header X-Forwarded-Host "";',
            'proxy_set_header X-Forwarded-Proto "";',
            'proxy_set_header X-Real-IP "";',
            "proxy_set_header X-Modora-Source $remote_addr;",
        ):
            assert directive in block
    assert 'auth_basic "Modora staging";' in config
    credentials = config.split("location /v1/api_credentials/ {", 1)[1].split("}", 1)[0]
    assert 'proxy_set_header Authorization "";' in credentials
    assert "proxy_set_header X-Modora-Source $remote_addr;" in credentials
    assert "location = /v1/api_credentials/self { return 404; }" in config
    scheduling = config.split(
        "location ~ ^/v1/(customers$|(locations|services|providers|provider_assignments|schedules|schedule_exceptions|booking_policy|appointment_buffers|appointment_offerings|appointment_availability|appointment_calendar|appointments)(/|$)) {",
        1,
    )[1].split("}", 1)[0]
    assert "proxy_pass http://web:8000;" in scheduling
    assert 'proxy_set_header Authorization "";' in scheduling
    assert 'proxy_set_header X-Forwarded-For "";' in scheduling
    assert "proxy_set_header X-Modora-Source $remote_addr;" in scheduling
    import re

    pattern = (
        r"^/v1/(customers$|(locations|services|providers|provider_assignments|schedules|"
        r"schedule_exceptions|booking_policy|appointment_buffers|appointment_offerings|"
        r"appointment_availability|appointment_calendar|appointments)(/|$))"
    )
    for decision_path in (
        "/v1/appointments",
        "/v1/appointment_calendar",
        "/v1/appointments/00000000-0000-4000-8000-000000000001/confirm",
        "/v1/appointments/00000000-0000-4000-8000-000000000001/decline",
        "/v1/appointments/00000000-0000-4000-8000-000000000001/check_in",
        "/v1/appointments/00000000-0000-4000-8000-000000000001/complete",
        "/v1/appointments/00000000-0000-4000-8000-000000000001/no_show",
        "/v1/appointments/00000000-0000-4000-8000-000000000001/notifications",
    ):
        assert re.match(pattern, decision_path)


def test_public_profile_proxy_remains_reviewer_authenticated():
    from pathlib import Path

    config = Path("deploy/staging/nginx.conf").read_text()
    pattern = (
        'location ~ "^/v1/public/profiles/[a-z0-9-]{1,64}'
        '(/(appointment_booking|appointment_availability|appointments(/[0-9a-f-]{36}/(reschedule|cancel))?))?$" {'
    )
    block = config.split(pattern, 1)[1].split("}", 1)[0]
    assert 'auth_basic "Modora staging";' in config
    assert "auth_basic" not in block
    assert "proxy_pass http://web:8000;" in block
    for header in (
        "Authorization",
        "Forwarded",
        "X-Forwarded-For",
        "X-Forwarded-Host",
        "X-Forwarded-Proto",
        "X-Real-IP",
    ):
        assert f'proxy_set_header {header} "";' in block
    assert "proxy_set_header X-Modora-Source $remote_addr;" in block
