from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from src.app.module.legal import legal_service
from src.app.module.legal.legal_utils import markdown_to_safe_html
from src.app.module.legal.legal_validation import PublishLegal


def test_publish_legal_validation_semver() -> None:
    """PublishLegal enforces semver version format and minimum content length."""
    valid = PublishLegal.model_validate(
        {
            "body": {
                "title": "Privacy Policy",
                "content": "## Privacy\nWe collect only necessary data.",
                "version": "1.0.0",
                "requires_reconsent": True,
            }
        }
    )
    assert valid.body.version == "1.0.0"

    with pytest.raises(ValidationError):
        PublishLegal.model_validate(
            {
                "body": {
                    "content": "## Privacy\nWe collect only necessary data.",
                    "version": "v1",
                }
            }
        )


def test_markdown_to_safe_html_escapes_xss() -> None:
    """Raw HTML and javascript: links must be neutralized when rendering HTML pages."""
    rendered = markdown_to_safe_html(
        "## Policy\n- **Rule** <script>alert(1)</script> [bad](javascript:alert(1)) [ok](https://example.com)"
    )
    assert "<script>" not in rendered
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered
    assert "javascript:" not in rendered
    assert 'href="https://example.com"' in rendered


@pytest.mark.asyncio
async def test_public_html_legal_pages_no_auth_wall(
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Store URLs (/legal/*, /privacy-policy, /terms, /account-deletion) render 200 HTML without auth."""
    monkeypatch.setattr(
        legal_service.LegalService,
        "get_active_legal",
        AsyncMock(
            return_value={
                "doc_type": "privacy_policy",
                "title": "Privacy Policy",
                "version": "1.2.0",
                "effective_date": "2026-12-07T00:00:00Z",
                "content": "## Data\nWe protect user privacy.",
            }
        ),
    )

    res_html = await async_client.get("/privacy-policy")
    assert res_html.status_code == 200
    assert "text/html" in res_html.headers["content-type"]
    assert "Privacy Policy" in res_html.text
    assert "Version 1.2.0" in res_html.text

    res_del = await async_client.get("/account-deletion")
    assert res_del.status_code == 200
    assert "Account &amp; Data Deletion" in res_del.text


@pytest.mark.asyncio
async def test_legal_api_etag_and_admin_guard(
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Public JSON returns ETag + Cache-Control (and 304 on match); admin route requires auth."""
    monkeypatch.setattr(
        legal_service.LegalService,
        "get_active_legal",
        AsyncMock(
            return_value={
                "doc_type": "privacy_policy",
                "title": "Privacy Policy",
                "version": "1.0.0",
                "content": "## Policy\nDetails here.",
            }
        ),
    )

    res = await async_client.get("/api/v1/legal/privacy_policy")
    assert res.status_code == 200
    assert res.headers["etag"] == '"privacy_policy:1.0.0"'
    assert "must-revalidate" in res.headers["cache-control"]

    res_304 = await async_client.get(
        "/api/v1/legal/privacy_policy",
        headers={"If-None-Match": '"privacy_policy:1.0.0"'},
    )
    assert res_304.status_code == 304

    unauth_publish = await async_client.post(
        "/api/v1/admin/legal/privacy_policy",
        json={"content": "## Policy\nUnauthorized attempt.", "version": "2.0.0"},
    )
    assert unauth_publish.status_code == 401


@pytest.mark.asyncio
async def test_legal_bundle_and_reconsent_check(
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /api/v1/legal/active bundles both policies and check_user_reconsent detects updates."""
    bundle = {
        "terms_and_conditions": {
            "doc_type": "terms_and_conditions",
            "title": "Terms & Conditions",
            "version": "1.1.0",
            "requires_reconsent": True,
            "content": "## Terms\nUpdated.",
        },
        "privacy_policy": {
            "doc_type": "privacy_policy",
            "title": "Privacy Policy",
            "version": "1.0.0",
            "requires_reconsent": False,
            "content": "## Privacy\nStandard.",
        },
    }
    monkeypatch.setattr(
        legal_service.LegalService,
        "get_active_bundle",
        AsyncMock(return_value=bundle),
    )

    res = await async_client.get("/api/v1/legal/active")
    assert res.status_code == 200
    assert res.headers["etag"] == '"bundle:1.1.0:1.0.0"'
    data = res.json()["data"]
    assert data["terms_and_conditions"]["version"] == "1.1.0"
    assert data["privacy_policy"]["version"] == "1.0.0"

    monkeypatch.setattr(
        legal_service, "get_active_bundle", AsyncMock(return_value=bundle)
    )
    status_outdated = await legal_service.check_user_reconsent("1.0.0", "1.0.0")
    assert status_outdated["requiresReconsent"] is True
    status_ok = await legal_service.check_user_reconsent("1.1.0", "1.0.0")
    assert status_ok["requiresReconsent"] is False


def test_default_legal_documents_cover_live_platform_features() -> None:
    """Default Terms & Privacy cover Buy & Sell escrow, Coin/Sparks, Giveaways, Feedback & disclaimers."""
    from src.app.module.legal.legal_model import LegalDocType
    from src.app.module.legal.legal_utils import default_legal_document

    privacy = default_legal_document(LegalDocType.PRIVACY_POLICY)
    terms = default_legal_document(LegalDocType.TERMS_AND_CONDITIONS)

    assert privacy["version"] == "2.0.0"
    assert terms["version"] == "2.0.0"
    assert "Buy & Sell" in privacy["content"]
    assert "Public Feedback" in privacy["content"]
    assert "TrxID" in privacy["content"]
    assert "Konami" in terms["content"]
    assert "10 hours" in terms["content"]
    assert "72 hours" in terms["content"]
    assert "LIMITATION OF LIABILITY" in terms["content"].upper()
    assert "AS IS" in terms["content"]
    assert "Indemnification" in terms["content"]
