"""Content verification and safe registry edits; all HTTP uses MockTransport."""
import json

import httpx
import pytest
import yaml

from tools import verify_entry as verifier


@pytest.fixture
def entry():
    return dict(org_slug="example-mi", platform="html_board",
                platform_url="https://example.gov/meetings", verified=False)


def check(entry, handler):
    with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True) as client:
        return verifier.verify_entry(entry, client)


def html_response(html, status=200):
    return lambda request: httpx.Response(status, text=html)


@pytest.mark.parametrize("html,expected,count", [
    ('<a href="a.pdf">Packet</a><a href="b.PDF?x=1">Packet</a>'
     '<a href="/docs"><span>MINUTES</span></a>', "OK", 3),
    ('<a href="a.pdf">Agenda</a><a href="b.pdf">Minutes</a>', "OK", 2),
    ('<a href="/agenda">Agenda</a><a href="/minutes">minutes</a>'
     '<a href="/other">Agenda archive</a>', "OK", 3),
    ('<p>Agenda and minutes are coming soon</p>', "EMPTY", 0),
    ('<script>var x="<a href=\"x.pdf\">Minutes</a>";</script>'
     '<a href="#minutes">Minutes</a><a href="javascript:void(0)">Agenda</a>', "EMPTY", 0),
])
def test_html_board_link_evidence(entry, html, expected, count):
    result = check(entry, html_response(html))
    assert result["status"] == expected
    assert result["assets"] == count


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_http_errors_never_verify(entry, status):
    result = check(entry, html_response('<a href="x.pdf">Agenda</a>' * 3, status))
    assert result["status"] == "FAIL"
    assert str(status) in result["detail"]


def test_redirect_to_homepage_even_with_navigation_links(entry):
    def handler(request):
        if request.url.path == "/meetings":
            return httpx.Response(302, headers={"Location": "/"})
        return httpx.Response(200, text='<a href="/agenda">Agenda</a>' * 3)
    assert check(entry, handler)["status"] == "REDIRECT"


def test_redirect_to_new_meeting_index_is_allowed(entry):
    def handler(request):
        if request.url.path == "/meetings":
            return httpx.Response(301, headers={"Location": "/new-meetings"})
        return httpx.Response(200, text='<a href="packet.pdf">Agenda</a>' * 3)
    result = check(entry, handler)
    assert result["status"] == "OK"
    assert result["final_url"].endswith("/new-meetings")


@pytest.mark.parametrize("exception", [httpx.ReadTimeout, httpx.ConnectError])
def test_network_failure(entry, exception):
    def handler(request):
        raise exception("test failure", request=request)
    assert check(entry, handler)["status"] == "FAIL"


def test_missing_url(entry):
    entry.pop("platform_url")
    assert check(entry, lambda request: pytest.fail("unexpected request"))["status"] == "FAIL"


def test_direct_skip(entry):
    entry.update(platform="direct")
    entry.pop("platform_url")
    assert check(entry, lambda request: pytest.fail("direct must not fetch"))["status"] == "SKIP"


@pytest.mark.parametrize("url,html,status", [
    ("https://example.gov/AgendaCenter", "<html>Index</html>", "OK"),
    ("https://example.gov/meetings", "Government Websites by CivicPlus", "OK"),
    ("https://example.gov/meetings", "<html>Other vendor</html>", "FAIL"),
])
def test_civicengage_signature(entry, url, html, status):
    entry.update(platform="civicengage", platform_url=url)
    assert check(entry, html_response(html))["status"] == status


@pytest.mark.parametrize("data,expected", [
    ([{"Unique": "ABC123", "Name": "Board Meeting", "Date": "2026-11-17"}], "OK"),
    ([], "EMPTY"), ({"error": "No database"}, "EMPTY"), ([{}], "EMPTY"),
])
def test_boarddocs_requires_nonempty_board_data(entry, data, expected):
    entry.update(platform="boarddocs", platform_url="https://go.boarddocs.com/mi/example/Board.nsf/Public")
    paths = []
    def handler(request):
        paths.append(request.url.path)
        if "BD-GETMeetingsListForSEO" in request.url.path:
            return httpx.Response(200, json=data)
        return httpx.Response(200, text="<title>BoardDocs</title>")
    result = check(entry, handler)
    assert result["status"] == expected
    assert paths[-1].endswith("/BD-GETMeetingsListForSEO")


def test_boarddocs_rejects_brand_shell_as_board_data(entry):
    entry.update(platform="boarddocs", platform_url="https://go.boarddocs.com/mi/example/Board.nsf/Public")
    assert check(entry, html_response("<title>BoardDocs</title>"))["status"] == "FAIL"


@pytest.mark.parametrize("html,expected", [
    ("<title>Example School - BoardBook Premier</title>", "OK"),
    ("<title>Page Not Found</title>", "EMPTY"), ("<body>No title</body>", "EMPTY"),
])
def test_boardbook_title(entry, html, expected):
    entry.update(platform="boardbook", platform_url="https://meetings.boardbook.org/Public/Organization/123")
    assert check(entry, html_response(html))["status"] == expected


def test_boardbook_tenant_change_fails(entry):
    entry.update(platform="boardbook", platform_url="https://meetings.boardbook.org/Public/Organization/123")
    def handler(request):
        if request.url.path.endswith("/123"):
            return httpx.Response(302, headers={"Location": "/Public/Organization/456"})
        return httpx.Response(200, text="<title>Other School</title>")
    assert check(entry, handler)["status"] == "FAIL"


@pytest.mark.parametrize("html,expected,count", [
    ('<table><tr><th>Meeting Date</th></tr><tr><td>11/17/2026</td>'
     '<td><a href="MeetingDetail.aspx?ID=1">Board</a></td></tr></table>', "OK", 1),
    ('<table><tr><td>No records to display.</td></tr></table>', "EMPTY", 0),
    ('<table><tr><th>Meeting Date</th></tr></table>', "EMPTY", 0),
    ('<div><a href="MeetingDetail.aspx?ID=1">Calendar</a></div>', "EMPTY", 0),
])
def test_legistar_html_fallback(entry, html, expected, count):
    """HTML fallback path: API unavailable, falls back to table-row parsing."""
    entry.update(platform="legistar", platform_url="https://example.legistar.com/Calendar.aspx")
    def handler(request):
        if "webapi.legistar.com" in str(request.url):
            raise httpx.ConnectError("API unreachable", request=request)
        return httpx.Response(200, text=html)
    result = check(entry, handler)
    assert (result["status"], result["assets"]) == (expected, count)


def test_legistar_api_live(entry):
    """OData API path: API returns 200 → OK regardless of calendar HTML."""
    entry.update(platform="legistar", platform_url="https://example.legistar.com/Calendar.aspx")
    def handler(request):
        if "webapi.legistar.com" in str(request.url):
            return httpx.Response(200, json=[{"EventItemId": 1}])
        return httpx.Response(200, text="<p>No records to display.</p>")
    result = check(entry, handler)
    assert result["status"] == "OK"


def test_legistar_api_disabled(entry):
    """API returns 500 (LegistarConnectionString not configured) → FAIL."""
    entry.update(platform="legistar", platform_url="https://example.legistar.com/Calendar.aspx")
    def handler(request):
        if "webapi.legistar.com" in str(request.url):
            return httpx.Response(500, text="LegistarConnectionString not set up")
        return httpx.Response(200, text="<p>Portal page</p>")
    result = check(entry, handler)
    assert result["status"] == "FAIL"
    assert "disabled" in result["detail"]


def test_unknown_platform_requires_manual_check(entry):
    entry["platform"] = "civicclerk"
    assert check(entry, html_response("<title>Portal</title>"))["status"] == "SKIP"


def test_request_delay_covers_subrequests(monkeypatch):
    times = iter([10.0, 10.1, 10.5, 10.7, 11.0])
    sleeps = []
    monkeypatch.setattr(verifier.time, "monotonic", lambda: next(times))
    monkeypatch.setattr(verifier.time, "sleep", sleeps.append)
    delay = verifier.RequestDelay(.5)
    for _ in range(3):
        delay(httpx.Request("GET", "https://example.gov"))
    assert sleeps == pytest.approx([.4, .3])


@pytest.mark.parametrize("source", [
    '# comment\n- name: "A"\n  org_slug: a-mi\n  platform: html_board\n'
    '  verified: false # remove this field\n  notes: |\n    verified: false is prose\n'
    '- org_slug: b-mi\n  platform: html_board\n  verified: false\n',
    '- {org_slug: a-mi, verified: false, platform: html_board}\n'
    '- {org_slug: b-mi, platform: html_board, verified: false}\n',
    '- verified: false\n  org_slug: a-mi\n  platform: html_board\n'
    '- org_slug: b-mi\n  platform: html_board\n  verified: false\n',
    '- org_slug: a-mi\r\n  platform: html_board\r\n  verified: false\r\n'
    '- org_slug: b-mi\r\n  platform: html_board\r\n  verified: false\r\n',
])
def test_fix_only_ok_entry_preserves_other_content(tmp_path, source):
    path = tmp_path / "test.yaml"
    path.write_bytes(source.encode())
    assert verifier.fix_registry(path, source, [
        dict(org_slug="a-mi", status="OK"), dict(org_slug="b-mi", status="EMPTY")]) == 1
    updated = path.read_bytes().decode()
    entries = yaml.safe_load(updated)
    assert "verified" not in entries[0]
    assert entries[1]["verified"] is False
    if "# comment" in source:
        assert '# comment\n- name: "A"' in updated
        assert "    verified: false is prose" in updated
    assert verifier.fix_registry(path, updated, [dict(org_slug="a-mi", status="OK")]) == 0


def test_fix_no_success_leaves_bytes_unchanged(tmp_path):
    source = '- org_slug: a-mi\n  platform: html_board\n  verified: false\n'
    path = tmp_path / "test.yaml"
    path.write_text(source)
    assert verifier.fix_registry(path, source, [dict(org_slug="a-mi", status="FAIL")]) == 0
    assert path.read_text() == source


def test_fix_refuses_concurrent_edit(tmp_path):
    source = '- org_slug: a-mi\n  platform: html_board\n  verified: false\n'
    path = tmp_path / "test.yaml"
    path.write_text(source + "# someone edited this\n")
    with pytest.raises(ValueError, match="changed during verification"):
        verifier.fix_registry(path, source, [dict(org_slug="a-mi", status="OK")])
    assert path.read_text().endswith("# someone edited this\n")


def test_cli_filter_fix_and_json(tmp_path, monkeypatch, capsys):
    path = tmp_path / "xx.yaml"
    path.write_text(yaml.safe_dump([
        dict(org_slug="a-mi", platform="html_board", platform_url="https://example.gov/a", verified=False),
        dict(org_slug="b-mi", platform="html_board", platform_url="https://example.gov/b"),
        dict(org_slug="c-mi", platform="html_board", platform_url="https://example.gov/c", verified=False),
    ]))
    requested = []
    def handler(request):
        requested.append(request.url.path)
        return httpx.Response(200, text='<a href="one.pdf">Agenda</a>' * 3)
    real_client = httpx.Client
    monkeypatch.setattr(verifier.httpx, "Client", lambda **kwargs: real_client(
        transport=httpx.MockTransport(handler), **kwargs))
    assert verifier.main(["--registry", str(path), "--all-unverified", "--slug", "a-mi",
                          "--fix", "--json", "--delay", "0"]) == 0
    captured = capsys.readouterr()
    assert [r["org_slug"] for r in json.loads(captured.out)] == ["a-mi"]
    assert "Cleared" in captured.err
    assert requested == ["/a"]
    entries = yaml.safe_load(path.read_text())
    assert "verified" not in entries[0] and entries[2]["verified"] is False


@pytest.mark.parametrize("source", ["mi: {}", "[123]", "[{}]",
    '- org_slug: a-mi\n  platform: direct\n- org_slug: a-mi\n  platform: direct\n'])
def test_bad_registry_rejected(source):
    with pytest.raises(ValueError):
        verifier.load_registry(source)


@pytest.mark.parametrize("flag,value", [("--delay", "-1"), ("--timeout", "0"),
                                        ("--timeout", "nan"), ("--delay", "inf")])
def test_bad_request_options_rejected(flag, value):
    with pytest.raises(SystemExit) as exc:
        verifier.main([flag, value])
    assert exc.value.code == 2
