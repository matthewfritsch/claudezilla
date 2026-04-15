"""Lightweight ticket title generation via the Anthropic SDK (haiku)."""

from __future__ import annotations


def generate_title(description: str) -> str:
    """
    Generate a concise 5-8 word ticket title from a raw problem description.

    Uses claude-haiku for speed.  Falls back to a truncated version of the
    description on any error (missing API key, network issue, etc.).
    """
    try:
        import anthropic

        client = anthropic.Anthropic()
        msg = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=30,
            messages=[
                {
                    "role": "user",
                    "content": (
                        "Generate a concise 5-8 word ticket title for this problem. "
                        "Output ONLY the title — no quotes, no punctuation at the end, "
                        "no explanation.\n\n"
                        f"Problem: {description}"
                    ),
                }
            ],
        )
        title = msg.content[0].text.strip().strip('"').strip("'")
        if title:
            return title
        words = description.split()
        return " ".join(words[:8])[:60].strip()
    except Exception:
        words = description.split()
        return " ".join(words[:8])[:60].strip()
