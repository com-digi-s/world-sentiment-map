from backend.app.api import routes


class _DummyResponse:
    status_code = 404
    text = ""


def test_fetch_article_meta_returns_3_tuple_on_http_error(monkeypatch):
    def fake_get(*args, **kwargs):
        return _DummyResponse()

    monkeypatch.setattr(routes.httpx, "get", fake_get)
    result = routes._fetch_article_meta("https://example.com/article")
    assert isinstance(result, tuple)
    assert len(result) == 3
    assert result == (None, None, None)
