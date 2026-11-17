"""Scaffolding and detection tests; no live HTTP calls."""
import httpx
import pytest
import yaml

from tools import add_org


@pytest.mark.parametrize("url,expected", [
    ("https://go.boarddocs.com/mi/example/Board.nsf/Public", "boarddocs"),
    ("https://example.legistar.com/Calendar.aspx", "legistar"),
    ("https://example.portal.civicclerk.com/", "civicclerk"),
    ("https://meetings.boardbook.org/Public/Organization/123", "boardbook"),
    ("https://example.primegov.com/public/portal", "primegov"),
    ("https://example.granicus.com/ViewPublisher.php?view_id=1", "granicus"),
    ("https://example.granicusideas.com/", "granicus"),
])
def test_known_vendor_needs_no_fetch(url, expected):
    def handler(request):
        pytest.fail("known vendor URL should not require fetching")
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert add_org.detect_platform(url, client) == expected


@pytest.mark.parametrize("html,expected", [
    ("<div id='AgendaCenterContent'>Index</div>", "civicengage"),
    ("<a href='/AGENDACENTER'>Meetings</a> civicweb", "civicengage"),
    ("<iframe src='https://example.civicweb.net/Portal/'>", "civicweb"),
    ("<p>Documents and minutes</p>", "html_board"),
])
def test_html_detection_fetches_once(html, expected):
    calls = []
    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, text=html)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert add_org.detect_platform("https://example.gov/meetings", client) == expected
    assert len(calls) == 1


def test_redirected_vendor_is_detected():
    def handler(request):
        if request.url.host == "example.gov":
            return httpx.Response(302, headers={"Location": "https://example.legistar.com/Calendar.aspx"})
        return httpx.Response(200, text="<title>Calendar</title>")
    with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True) as client:
        assert add_org.detect_platform("https://example.gov/meetings", client) == "legistar"


@pytest.mark.parametrize("url", [
    "https://example.gov/?url=https://go.boarddocs.com/mi/wrong/Board.nsf/Public",
    "https://legistar.com.example.gov/meetings",
])
def test_vendor_in_query_or_unrelated_hostname_is_not_enough(url):
    with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, text="Documents"))) as client:
        assert add_org.detect_platform(url, client) == "html_board"


def test_scaffold_is_valid_yaml_with_all_required_placeholders():
    url = 'https://example.gov/meetings?type=agenda&quote="value"'
    text = add_org.scaffold(url, "civicengage")
    entry, = yaml.safe_load(text)
    assert entry == dict(name="BODY NAME HERE", org_slug="SLUG-HERE-XX", place="PLACE HERE",
                        state="xx", level="city", platform="civicengage", platform_url=url,
                        priority=2, verified=False,
                        notes="Detected: civicengage. Confirm URL serves meeting documents.")
    assert "# city | county | township | school" in text


def test_primegov_dispatch_id_is_scaffolded():
    entry, = yaml.safe_load(add_org.scaffold("https://example.primegov.com/public/portal", "primegov"))
    assert entry["platform_id"] == "example"


def test_cli_network_failure_prints_unverified_fallback(monkeypatch, capsys):
    def handler(request):
        raise httpx.ConnectError("offline", request=request)
    real_client = httpx.Client
    monkeypatch.setattr(add_org.httpx, "Client", lambda **kwargs: real_client(
        transport=httpx.MockTransport(handler), **kwargs))
    assert add_org.main(["https://example.gov/meetings"]) == 0
    captured = capsys.readouterr()
    entry, = yaml.safe_load(captured.out)
    assert entry["platform"] == "html_board" and entry["verified"] is False
    assert "Could not inspect URL" in captured.err


@pytest.mark.parametrize("url", ["example.gov/agenda", "file:///etc/passwd", "https://"])
def test_cli_rejects_non_http_absolute_urls(url):
    with pytest.raises(SystemExit) as exc:
        add_org.main([url])
    assert exc.value.code == 2


def test_cli_boarddocs_output(capsys):
    assert add_org.main(["https://go.boarddocs.com/mi/example/Board.nsf/Public"]) == 0
    captured = capsys.readouterr()
    entry, = yaml.safe_load(captured.out)
    assert entry["platform"] == "boarddocs"
    assert captured.err == ""


def test_granicusideas_warns_about_archive_requirements(capsys):
    assert add_org.main(["https://example.granicusideas.com/"]) == 0
    captured = capsys.readouterr()
    assert yaml.safe_load(captured.out)[0]["platform"] == "granicus"
    assert "view_id=N" in captured.err
