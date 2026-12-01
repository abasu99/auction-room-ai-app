from typing import Any

import httpx
import pytest

from backend.app.tools.scouting import configured_search


def test_tavily_search_and_provider_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BRAVE_API_KEY", "test-brave-key")
    monkeypatch.setenv("TAVILY_API_KEY", "test-tavily-key")

    def search(url: str, **kwargs: Any) -> httpx.Response:
        assert url == "https://api.tavily.com/search"
        assert kwargs["headers"]["Authorization"] == "Bearer test-tavily-key"
        assert kwargs["json"]["query"] == "IPL auction"
        return httpx.Response(200, request=httpx.Request("POST", url), json={"results": [
            {"title": "IPL", "url": "https://www.iplt20.com/", "content": "Auction details"},
            {"title": "Invalid link", "url": "javascript:void(0)"},
        ]})

    monkeypatch.setattr(httpx, "post", search)
    provider = configured_search()
    assert provider and provider.label == "Tavily"
    assert provider.search("IPL auction") == [
        {"title": "IPL", "url": "https://www.iplt20.com/", "description": "Auction details"},
    ]
    monkeypatch.delenv("TAVILY_API_KEY")
    provider = configured_search()
    assert provider and provider.label == "Brave Search"
    monkeypatch.delenv("BRAVE_API_KEY")
    assert configured_search() is None
