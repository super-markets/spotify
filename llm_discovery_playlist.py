#!/usr/bin/env python3
"""
Build a discovery playlist (Gemini + Spotify search).

- Genres: see GENRE_SOURCE (listening = top artists; library = all likes; both).
- LLM context: JSON {artist, title} capped by MAX_TRACKS_IN_LLM_JSON.
- Prompts: edit prompts.py

  uv run llm_discovery_playlist.py
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from collections import Counter
from datetime import datetime
from typing import Any, Literal

import spotipy
from dotenv import load_dotenv
from google import genai
from google.genai import types
from spotipy.cache_handler import CacheFileHandler
from spotipy.oauth2 import SpotifyOAuth

import prompts

_PROJECT = os.path.dirname(os.path.abspath(__file__))
_CACHE = os.path.join(_PROJECT, ".cache")

SCOPES = "user-library-read user-top-read playlist-modify-private"


def spotify_client() -> spotipy.Spotify:
    load_dotenv(os.path.join(_PROJECT, ".env"))
    return spotipy.Spotify(
        auth_manager=SpotifyOAuth(
            client_id=os.getenv("SPOTIPY_CLIENT_ID"),
            client_secret=os.getenv("SPOTIPY_CLIENT_SECRET"),
            redirect_uri=os.getenv(
                "SPOTIPY_REDIRECT_URI", "http://127.0.0.1:9090/callback"
            ),
            scope=SCOPES,
            cache_handler=CacheFileHandler(cache_path=_CACHE),
        )
    )


def fetch_top_tracks_all_ranges(sp: spotipy.Spotify) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for time_range in ("long_term", "medium_term", "short_term"):
        offset = 0
        while offset < 100:
            batch = sp.current_user_top_tracks(
                time_range=time_range, limit=50, offset=offset
            )
            items = batch.get("items") or []
            for t in items:
                tid = t.get("id")
                if tid and tid not in seen:
                    seen.add(tid)
                    out.append(t)
            if len(items) < 50:
                break
            offset += 50
    return out


def fetch_top_artists_merged(sp: spotipy.Spotify) -> list[dict[str, Any]]:
    """Long → medium → short top artists, deduped; order = listening priority."""
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for time_range in ("long_term", "medium_term", "short_term"):
        offset = 0
        while offset < 100:
            batch = sp.current_user_top_artists(
                time_range=time_range, limit=50, offset=offset
            )
            items = batch.get("items") or []
            for a in items:
                aid = a.get("id")
                if aid and aid not in seen:
                    seen.add(aid)
                    out.append(a)
            if len(items) < 50:
                break
            offset += 50
    return out


def top_genres_from_top_artists(
    sp: spotipy.Spotify, top_n: int
) -> list[tuple[str, int]]:
    artists = fetch_top_artists_merged(sp)
    need_fetch: list[str] = []
    id_genres: dict[str, list[str]] = {}
    for a in artists:
        aid = a["id"]
        g = a.get("genres") or []
        if g:
            id_genres[aid] = g
        else:
            need_fetch.append(aid)
    for i in range(0, len(need_fetch), 50):
        for a in sp.artists(need_fetch[i : i + 50]).get("artists") or []:
            id_genres[a["id"]] = a.get("genres") or []

    c: Counter[str] = Counter()
    for idx, a in enumerate(artists):
        weight = max(1, 200 - idx)
        for g in id_genres.get(a["id"], []):
            c[g] += weight
    return c.most_common(top_n)


def build_context_tracks_for_llm(
    sp: spotipy.Spotify, target: int
) -> list[dict[str, Any]]:
    tracks = fetch_top_tracks_all_ranges(sp)
    ids = {t["id"] for t in tracks if t.get("id")}
    offset = 0
    while len(tracks) < target:
        page = sp.current_user_saved_tracks(
            limit=min(50, target - len(tracks) + 10), offset=offset
        )
        items = page.get("items") or []
        if not items:
            break
        for row in items:
            t = row.get("track") or {}
            tid = t.get("id")
            if not tid or tid in ids:
                continue
            ids.add(tid)
            tracks.append(t)
            if len(tracks) >= target:
                break
        offset += len(items)
        if len(items) < 50:
            break
    return tracks[:target]


def all_saved_track_ids(sp: spotipy.Spotify) -> set[str]:
    ids: set[str] = set()
    offset = 0
    while True:
        page = sp.current_user_saved_tracks(limit=50, offset=offset)
        items = page.get("items") or []
        for row in items:
            t = row.get("track") or {}
            if t.get("id"):
                ids.add(t["id"])
        if len(items) < 50:
            break
        offset += 50
    return ids


def top_genres_from_entire_saved_library(
    sp: spotipy.Spotify, top_n: int
) -> tuple[list[tuple[str, int]], int]:
    print("Scanning all liked songs for library genre counts…")
    per_track_artist_ids: list[str] = []
    offset = 0
    n_saved = 0
    while True:
        page = sp.current_user_saved_tracks(limit=50, offset=offset)
        items = page.get("items") or []
        for row in items:
            t = row.get("track") or {}
            arts = t.get("artists") or []
            if arts and arts[0].get("id"):
                per_track_artist_ids.append(arts[0]["id"])
            n_saved += 1
        if len(items) < 50:
            break
        offset += 50

    seen_a: set[str] = set()
    unique_order: list[str] = []
    for aid in per_track_artist_ids:
        if aid not in seen_a:
            seen_a.add(aid)
            unique_order.append(aid)

    id_to_genres: dict[str, list[str]] = {}
    for i in range(0, len(unique_order), 50):
        chunk = unique_order[i : i + 50]
        for a in sp.artists(chunk).get("artists") or []:
            id_to_genres[a["id"]] = a.get("genres") or []

    c: Counter[str] = Counter()
    for aid in per_track_artist_ids:
        for g in id_to_genres.get(aid, []):
            c[g] += 1

    return c.most_common(top_n), n_saved


def tracks_to_context_json(tracks: list[dict[str, Any]]) -> str:
    rows = []
    for t in tracks:
        art = (t.get("artists") or [{}])[0].get("name") or "?"
        rows.append({"artist": art, "title": t.get("name") or "?"})
    return json.dumps(rows, ensure_ascii=False)


def rough_token_estimate(text: str) -> int:
    return max(1, len(text) // 4)


def _gemini_usage_and_cost(
    r: Any,
    *,
    usd_per_m_input: float,
    usd_per_m_output: float,
) -> tuple[dict[str, int | None], float | None]:
    """Parse usage_metadata; estimate USD (see Google AI pricing; edit caps if yours differ)."""
    um = getattr(r, "usage_metadata", None)
    if not um:
        return {}, None
    pin = getattr(um, "prompt_token_count", None)
    cout = getattr(um, "candidates_token_count", None)
    th = getattr(um, "thoughts_token_count", None) or 0
    info: dict[str, int | None] = {
        "prompt_tokens": pin,
        "output_tokens": cout,
        "thoughts_tokens": th if th else None,
    }
    if pin is None and cout is None:
        return info, None
    out_tok = (cout or 0) + (th or 0)
    cost = (pin or 0) / 1e6 * usd_per_m_input + out_tok / 1e6 * usd_per_m_output
    return info, cost


def llm_suggestions_gemini(
    *,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    usd_per_m_input: float,
    usd_per_m_output: float,
) -> tuple[list[dict[str, str]], dict[str, int | None], float | None]:
    client = genai.Client(api_key=api_key)
    full = f"{system_prompt}\n\n{user_prompt}"
    r = client.models.generate_content(
        model=model,
        contents=full,
        config=types.GenerateContentConfig(temperature=0.9),
    )
    text = (r.text or "").strip()
    m = re.search(r"\[[\s\S]*\]", text)
    if not m:
        raise ValueError(f"Gemini did not return JSON array: {text[:500]}")
    data = json.loads(m.group())
    out = []
    for item in data:
        if isinstance(item, dict) and item.get("artist") and item.get("title"):
            out.append(
                {"artist": str(item["artist"]).strip(), "title": str(item["title"]).strip()}
            )
    usage, cost = _gemini_usage_and_cost(
        r, usd_per_m_input=usd_per_m_input, usd_per_m_output=usd_per_m_output
    )
    return out, usage, cost


def _q(s: str) -> str:
    return s.replace('"', " ").strip()


def search_track_uri(
    sp: spotipy.Spotify, artist: str, title: str, banned: set[str]
) -> str | None:
    ta, tt = _q(artist), _q(title)
    q = f'track:"{tt}" artist:"{ta}"'
    try:
        res = sp.search(q=q, type="track", limit=8)
    except Exception:
        res = sp.search(q=f"{ta} {tt}", type="track", limit=8)
    items = (res.get("tracks") or {}).get("items") or []
    for tr in items:
        tid = tr.get("id")
        if tid and tid not in banned:
            return tr["uri"]
    return None


def run(
    *,
    max_tracks_in_llm_json: int,
    genre_count: int,
    genre_source: Literal["listening", "library", "both"],
    num_suggestions: int,
    model: str,
    playlist_name: str,
    dry_run: bool,
    google_api_key: str,
    gemini_usd_per_m_input: float,
    gemini_usd_per_m_output: float,
) -> None:
    sp = spotify_client()
    me = sp.current_user()
    uid = me["id"]
    display = me.get("display_name") or uid

    print("Loading liked track IDs (for exclusion)…")
    saved_ids = all_saved_track_ids(sp)
    n_liked = len(saved_ids)
    print(f"  {n_liked} liked tracks excluded from the playlist.")

    g_listen_str: str | None = None
    g_lib_str: str | None = None

    if genre_source in ("listening", "both"):
        print("Top genres from **listening** (merged top artists, long/medium/short)…")
        gl = top_genres_from_top_artists(sp, genre_count)
        for g, c in gl:
            print(f"    {g}: {c}")
        g_listen_str = prompts.format_genre_lines(gl)

    if genre_source in ("library", "both"):
        glib, n_scanned = top_genres_from_entire_saved_library(sp, genre_count)
        print(f"  Top genres from **library** ({n_scanned} likes):")
        for g, c in glib:
            print(f"    {g}: {c}")
        g_lib_str = prompts.format_genre_lines(glib)

    print(f"\nBuilding LLM context JSON (up to {max_tracks_in_llm_json} tracks)…")
    ctx_tracks = build_context_tracks_for_llm(sp, max_tracks_in_llm_json)
    context_json = tracks_to_context_json(ctx_tracks)

    user_prompt = prompts.build_user_prompt(
        context_json=context_json,
        genres_listening=g_listen_str,
        genres_library=g_lib_str,
        num_suggestions=num_suggestions,
    )
    prompt_chars = len(prompts.SYSTEM_PROMPT) + len(user_prompt)
    print(f"  {len(ctx_tracks)} tracks in JSON; ~{max(1, prompt_chars // 4)} tokens (rough len/4).")
    print(f"  All {n_liked} likes as JSON would be ~{max(1, n_liked * 48 // 4)} tokens (rough).\n")

    print(f"Asking Gemini ({model})…")
    suggestions, usage, est_cost = llm_suggestions_gemini(
        api_key=google_api_key,
        model=model,
        system_prompt=prompts.SYSTEM_PROMPT,
        user_prompt=user_prompt,
        usd_per_m_input=gemini_usd_per_m_input,
        usd_per_m_output=gemini_usd_per_m_output,
    )
    print(f"  Parsed {len(suggestions)} suggestions from JSON.")
    if usage:
        parts = [f"prompt_tokens={usage.get('prompt_tokens')}"]
        if usage.get("output_tokens") is not None:
            parts.append(f"output_tokens={usage['output_tokens']}")
        if usage.get("thoughts_tokens"):
            parts.append(f"thoughts_tokens={usage['thoughts_tokens']}")
        print(f"  API usage: {', '.join(parts)}")
    else:
        print("  API usage: (not returned by API for this call)")
    if est_cost is not None:
        print(
            f"  Est. cost (~${gemini_usd_per_m_input}/M in, ~${gemini_usd_per_m_output}/M out): ${est_cost:.4f} USD"
        )
        print("    (Edit GEMINI_USD_PER_M_* in script to match ai.google.dev/pricing)")
    print()

    if dry_run:
        print("— DRY_RUN: Gemini suggestions (no Spotify search / no playlist) —\n")
        for i, s in enumerate(suggestions, 1):
            print(f"  {i:2}. {s['artist']} – {s['title']}")
        print(f"\nDRY_RUN done ({len(suggestions)} tracks).")
        return

    uris: list[str] = []
    banned = set(saved_ids)
    for s in suggestions:
        uri = search_track_uri(sp, s["artist"], s["title"], banned)
        time.sleep(0.12)
        if uri:
            tid = uri.split(":")[-1]
            if tid not in banned:
                banned.add(tid)
                uris.append(uri)
                print(f"  ✓ {s['artist']} – {s['title']}")
        else:
            print(f"  ✗ not found / all results liked: {s['artist']} – {s['title']}")

    if not uris:
        print("No tracks to add. Raise NUM_SUGGESTIONS or edit prompts.py.")
        sys.exit(1)

    pname = playlist_name or f"LLM Discovery {datetime.now():%Y-%m-%d %H:%M}"
    pl = sp.user_playlist_create(
        uid,
        pname,
        public=False,
        description="Gemini + your taste; liked songs excluded.",
    )
    pid = pl["id"]
    for i in range(0, len(uris), 100):
        sp.playlist_add_items(pid, uris[i : i + 100])
    url = pl.get("external_urls", {}).get("spotify", "")
    print(f"\nPlaylist ‘{pname}’ ({len(uris)} tracks)\n{display}\n{url}")


if __name__ == "__main__":
    load_dotenv(os.path.join(_PROJECT, ".env"))

    # ----- edit below -----
    MAX_TRACKS_IN_LLM_JSON = 350
    GENRE_COUNT = 10
    # "listening" = top artists (long/medium/short), like long-term taste
    # "library" = all liked songs’ main-artist tags
    # "both" = include both blocks in the prompt (library pass is slower)
    GENRE_SOURCE = "both"
    NUM_SUGGESTIONS = 40
    MODEL = "gemini-3-flash-preview"
    PLAYLIST_NAME = "Gemini Weekly"
    DRY_RUN = False
    # Rough $/1M tokens for this model — adjust from https://ai.google.dev/gemini-api/docs/pricing
    GEMINI_USD_PER_M_INPUT = 0.50
    GEMINI_USD_PER_M_OUTPUT = 3.00
    # ----------------------

    key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
    if not key:
        print("Add GOOGLE_API_KEY or GEMINI_API_KEY to .env", file=sys.stderr)
        sys.exit(1)

    run(
        max_tracks_in_llm_json=MAX_TRACKS_IN_LLM_JSON,
        genre_count=GENRE_COUNT,
        genre_source=GENRE_SOURCE,
        num_suggestions=NUM_SUGGESTIONS,
        model=MODEL,
        playlist_name=PLAYLIST_NAME,
        dry_run=DRY_RUN,
        google_api_key=key,
        gemini_usd_per_m_input=GEMINI_USD_PER_M_INPUT,
        gemini_usd_per_m_output=GEMINI_USD_PER_M_OUTPUT,
    )
