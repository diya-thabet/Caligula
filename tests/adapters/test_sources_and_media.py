import io
import json
from datetime import UTC, datetime

import httpx
from PIL import Image

from caligula.adapters.media.image_sanitizer import sanitize_upload
from caligula.adapters.sources.wayback import WaybackClient


def geotagged_jpeg() -> bytes:
    img = Image.new("RGB", (4, 4), (200, 10, 10))
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"  # Make
    exif.get_ifd(0x8825)[2] = (36.0, 48.0, 0.0)  # GPSLatitude
    out = io.BytesIO()
    img.save(out, format="JPEG", exif=exif)
    return out.getvalue()


def test_upload_is_hashed_before_stripping_and_gps_kept_out_of_evidence():
    original = geotagged_jpeg()
    up = sanitize_upload(original, datetime(2026, 8, 10, tzinfo=UTC))
    assert up.stripped
    assert up.custody.gps is not None
    assert up.custody.original_sha256 != ""
    clean = Image.open(io.BytesIO(up.data))
    assert len(clean.getexif()) == 0
    assert clean.size == (4, 4)


def test_unknown_format_is_kept_but_marked_unstripped():
    up = sanitize_upload(b"%PDF-1.7 fake", datetime(2026, 8, 10, tzinfo=UTC))
    assert not up.stripped
    assert up.data == b"%PDF-1.7 fake"


def test_wayback_lists_captures_and_fetches_raw_mode():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url)
        if request.url.path == "/cdx/search/cdx":
            rows = [["timestamp", "original", "digest", "mimetype"],
                    ["20260301100000", "https://jort.example/a", "ABC", "application/pdf"]]
            return httpx.Response(200, content=json.dumps(rows))
        return httpx.Response(200, content=b"raw pdf bytes")

    client = WaybackClient(httpx.Client(transport=httpx.MockTransport(handler)))
    [cap] = client.captures("https://jort.example/a", since="2026")
    assert cap.captured_at == datetime(2026, 3, 1, 10, tzinfo=UTC)
    copy = client.fetch(cap.original, cap.timestamp)
    assert (copy.content, copy.captured_at) == (b"raw pdf bytes", cap.captured_at)
    assert seen[0].params["collapse"] == "digest"
    assert str(seen[1]) == "https://web.archive.org/web/20260301100000id_/https://jort.example/a"


def test_wayback_empty_response():
    client = WaybackClient(httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b""))))
    assert client.captures("https://nothing.example") == []


def test_live_fetcher_blocks_ssrf_redirects_and_oversized_bodies():
    import pytest

    from caligula.adapters.sources.web import LiveFetcher

    def fake_resolve(host, port, **kw):
        mapping = {
            "public.example": [(2, 1, 6, "", ("93.184.216.34", port))],
            "internal.example": [(2, 1, 6, "", ("127.0.0.1", port))],
        }
        return mapping[host]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/redir":
            return httpx.Response(302, headers={"location": "http://127.0.0.1:8000/secret"})
        if request.url.path == "/big":
            return httpx.Response(200, content=b"x" * 2048)
        return httpx.Response(200, content=b"ok", headers={"content-type": "text/plain"})

    fetcher = LiveFetcher(
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        max_bytes=1024,
        resolver=fake_resolve,
    )
    assert fetcher.fetch("https://public.example/page").content == b"ok"
    for bad in (
        "file:///etc/passwd",
        "http://127.0.0.1:8000/api/cases",
        "http://169.254.169.254/latest/meta-data/",
        "https://internal.example/admin",
        "https://public.example/redir",
    ):
        with pytest.raises(ValueError, match="refused"):
            fetcher.fetch(bad)
    with pytest.raises(ValueError, match="exceeds"):
        fetcher.fetch("https://public.example/big")


def test_public_reply_handles_uncaptured_absence_clusters(store):
    from datetime import UTC, datetime

    from caligula.adapters.presenters.public_reply import public_reply
    from caligula.application.investigation.single_agent import InvestigationResult
    from caligula.application.investigation.workspace import Mode
    from caligula.domain.model.claims import Allegation, SubClaim
    from caligula.domain.model.evidence import AbsenceFinding, Relation
    from caligula.domain.services.verdict import build_verdict

    allegation = Allegation(
        id="FC-1", text="no notice", subject="s", claim_type="procurement",
        subclaims=[SubClaim(id="C1", statement="no notice")], hypotheses=[], core_subclaims=["C1"],
    )
    finding = AbsenceFinding(subclaim_id="C1", relation=Relation.SUPPORTS, register_id="jort",
                             query="2026-017", searched_at=datetime(2026, 6, 1, tzinfo=UTC))
    verdict = build_verdict(store.corpus(), allegation, [], [], absences=[finding])
    res = InvestigationResult(verdict=verdict, summary="", trace=[], unknown_citations=[], stop_reason="done")
    reply = public_reply(res, Mode.FACTCHECK, store, claim_text="Is there a notice?")
    assert "Partly supported" in reply or "Could not be verified" in reply or "Supported" in reply
