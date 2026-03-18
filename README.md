# Spotify tools

Small Python utilities around the **Spotify Web API** (via [Spotipy](https://spotipy.readthedocs.io/)): peek at your library, and generate a **discovery-style playlist** using **Google Gemini** instead of Spotify’s recommender.

**Requirements:** Python **3.14+** and [**uv**](https://docs.astral.sh/uv/) (or any way to install deps from `pyproject.toml`).

---

## 1. Spotify app (one-time)

1. Open [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) → **Create app**.
2. In **Settings**:
   - Add a **Redirect URI** that matches what you use in code, e.g.  
     `http://127.0.0.1:9090/callback`
3. Note **Client ID** and **Client secret**.

The playlist script needs scopes such as **user-library-read**, **user-top-read**, and **playlist-modify-private**. The first time you run a script, your browser will ask you to approve them.

---

## 2. Environment variables

Create a **`.env`** file in the project root (it is gitignored):

```env
SPOTIPY_CLIENT_ID=your_spotify_client_id
SPOTIPY_CLIENT_SECRET=your_spotify_client_secret
# Optional if you use the default redirect in the code:
# SPOTIPY_REDIRECT_URI=http://127.0.0.1:9090/callback

# For llm_discovery_playlist.py only:
GOOGLE_API_KEY=your_key_from_google_ai_studio
# or: GEMINI_API_KEY=...
```

Get a Google key from [Google AI Studio](https://aistudio.google.com/apikey).

**Security:** Never commit `.env` or **`.cache`** (OAuth tokens; `.cache` is listed in `.gitignore`).

---

## 3. Install & run

```bash
cd /path/to/this/repo
uv sync
```

| Script | What it does |
|--------|----------------|
| **`main.py`** | Prints your **20 oldest** liked songs (Spotify order). |
| **`get_tracks.py`** | Prints a few **recent** liked tracks (demo auth). |
| **`llm_discovery_playlist.py`** | Builds taste context (top tracks + likes as JSON, genres from listening and/or library), asks **Gemini** for suggestions, resolves tracks on Spotify, **excludes anything in your likes**, then creates a **private playlist**. |

Examples:

```bash
uv run main.py
uv run get_tracks.py
uv run llm_discovery_playlist.py
```

OAuth tokens are stored in **`.cache`** next to the scripts (fixed path so login persists regardless of your shell’s current directory).

---

## 4. Configuring the discovery playlist

Edit the **`if __name__ == "__main__":`** block at the bottom of **`llm_discovery_playlist.py`**:

- **`MAX_TRACKS_IN_LLM_JSON`** — how many `{artist, title}` rows go to the model (caps tokens).
- **`GENRE_SOURCE`** — `"listening"` (top artists), `"library"` (all likes), or `"both"`.
- **`NUM_SUGGESTIONS`**, **`MODEL`**, **`PLAYLIST_NAME`**, **`DRY_RUN`** (`True` = no playlist, only print Gemini picks + API usage).
- **`GEMINI_USD_PER_M_INPUT` / `OUTPUT`** — rough cost estimate; match [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing).

Edit **`prompts.py`** to change system/user wording for Gemini.

---

## 5. Troubleshooting

| Issue | Idea |
|-------|------|
| **Port already in use** (`9090`) | Another Python process is still bound to the redirect port; `lsof -i :9090` then `kill <pid>`, or change redirect URI in Spotify app **and** in code. |
| **Invalid scope / re-auth** | Delete `.cache` and run again to log in with the scopes the script requests. |
| **Gemini errors** | Check model name and API key; preview models change names sometimes. |

---

## License

Whatever you choose — this repo is personal tooling unless you add a license file.
