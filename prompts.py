"""
Edit these strings to steer Gemini.

Note: Spotify’s Web API does **not** expose a genre per track — only per **artist**
(and coarse catalog tags). There is no “song genre” field; we approximate taste using
your top artists (listening) and/or genres of each liked track’s main artist (library).
"""

# Shown as the model’s instruction block (first part of the combined prompt).
SYSTEM_PROMPT = """You suggest music discoveries.

Reply with ONLY valid JSON: a single array of objects, each exactly:
{"artist": "Artist Name", "title": "Song Title"}

Rules:
- Real, released recordings only (no fictional tracks).
- Vary eras, scenes, and subgenres; lean toward discoveries and deep cuts over obvious hits.
- No duplicate artist–title pairs in your list.
- Do not suggest anything that appears in the listener’s JSON taste sample."""

# User message is built by build_user_prompt() below.


def format_genre_lines(genres: list[tuple[str, int]]) -> str:
    if not genres:
        return "(none)"
    return ", ".join(f"{g} ({c})" for g, c in genres)


def build_user_prompt(
    *,
    context_json: str,
    genres_listening: str | None,
    genres_library: str | None,
    num_suggestions: int,
) -> str:
    """
    genres_listening / genres_library: pre-formatted lines, e.g. "folk rock (120), …"
    Pass None to omit that block.
    """
    parts: list[str] = []

    parts.append(
        "The listener’s taste sample (JSON array of artist + title). "
        "Do not suggest any of these:\n\n"
        f"{context_json}\n"
    )

    if genres_listening:
        parts.append(
            "Genre signal from **listening** — derived from your top artists "
            "(long / medium / short term combined, higher rank = stronger weight). "
            "This is the closest API equivalent to “long-term genre taste”:\n"
            f"{genres_listening}\n"
        )

    if genres_library:
        parts.append(
            "Genre signal from **saved library** — each liked song’s main artist’s Spotify tags "
            "(weighted by how often that tag appears across likes):\n"
            f"{genres_library}\n"
        )

    parts.append(
        f"Suggest exactly {num_suggestions} songs this person might love but likely has not heard "
        "(or underplayed). Output JSON array only, no markdown or commentary."
    )

    return "\n".join(parts)
