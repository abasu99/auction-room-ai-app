from typing import Any

import httpx
import pytest

from backend.app.core.llm import BriefProviderError, LLM


def test_live_brief_surfaces_safe_model_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    def reject(url: str, **kwargs: Any) -> httpx.Response:
        request = httpx.Request("POST", url)
        return httpx.Response(404, request=request, json={
            "error": {"code": "model_not_found", "message": "private diagnostic"},
        })

    monkeypatch.setattr(httpx, "post", reject)
    with pytest.raises(BriefProviderError, match="model is unavailable") as error:
        LLM().profile("Find an Indian seamer for the death under Rs 4 Cr.", strict=True)
    assert "private diagnostic" not in str(error.value)
