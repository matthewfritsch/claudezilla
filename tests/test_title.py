"""Tests for claudezilla.title.generate_title."""

from __future__ import annotations

from unittest.mock import MagicMock, patch


def test_fallback_on_exception_is_short_and_word_bounded():
    """When the Anthropic client raises, fallback must be ≤ 60 chars and word-bounded."""
    long_desc = "We should have an interface for discussing a ticket with the agent at any time"

    with patch("anthropic.Anthropic", side_effect=Exception("no key")):
        from claudezilla.title import generate_title
        result = generate_title(long_desc)

    assert len(result) <= 60, f"fallback too long: {len(result)} chars"
    # Must not end mid-word: each token is a complete word from the input
    for word in result.split():
        assert word in long_desc.split(), f"word {word!r} not from original description"


def test_happy_path_returns_llm_title():
    """When the API returns a title, generate_title returns it stripped."""
    fake_content = MagicMock()
    fake_content.text = "  Agent-Generated Short Ticket Titles  "

    fake_response = MagicMock()
    fake_response.content = [fake_content]

    fake_client = MagicMock()
    fake_client.messages.create.return_value = fake_response

    with patch("anthropic.Anthropic", return_value=fake_client):
        from claudezilla.title import generate_title
        result = generate_title("the ticket names should be named by an agent")

    assert result == "Agent-Generated Short Ticket Titles"


def test_fallback_empty_llm_response_is_short():
    """When the API returns an empty string, fallback applies and result is ≤ 60 chars."""
    fake_content = MagicMock()
    fake_content.text = "   "  # empty after strip

    fake_response = MagicMock()
    fake_response.content = [fake_content]

    fake_client = MagicMock()
    fake_client.messages.create.return_value = fake_response

    desc = "read the status of this repository then show me all of the relevant fields"
    with patch("anthropic.Anthropic", return_value=fake_client):
        from claudezilla.title import generate_title
        result = generate_title(desc)

    assert len(result) <= 60
    assert result  # non-empty
