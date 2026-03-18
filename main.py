import os

import spotipy
from dotenv import load_dotenv
from spotipy.cache_handler import CacheFileHandler
from spotipy.oauth2 import SpotifyOAuth

_PROJECT = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(_PROJECT, ".env"))

N = 20


def main() -> None:
    sp = spotipy.Spotify(
        auth_manager=SpotifyOAuth(
            client_id=os.getenv("SPOTIPY_CLIENT_ID"),
            client_secret=os.getenv("SPOTIPY_CLIENT_SECRET"),
            redirect_uri="http://127.0.0.1:9090/callback",
            scope="user-library-read user-top-read",
            cache_handler=CacheFileHandler(
                cache_path=os.path.join(_PROJECT, ".cache")
            ),
        )
    )

    meta = sp.current_user_saved_tracks(limit=1, offset=0)
    total = meta.get("total") or 0
    if total == 0:
        print("No liked songs.")
        return

    take = min(N, total)
    offset = max(0, total - take)
    batch = sp.current_user_saved_tracks(limit=take, offset=offset)
    rows = list(reversed(batch.get("items") or []))

    print(f"First {take} songs you ever liked (oldest → newer)\n")
    for i, row in enumerate(rows, 1):
        t = row["track"]
        a = t["artists"][0]["name"] if t.get("artists") else "?"
        print(f"{i:2}. {a} – {t['name']}")


if __name__ == "__main__":
    main()
