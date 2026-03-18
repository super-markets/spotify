import os

import spotipy
from dotenv import load_dotenv
from spotipy.cache_handler import CacheFileHandler
from spotipy.oauth2 import SpotifyOAuth

_PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
_CACHE_PATH = os.path.join(_PROJECT_DIR, ".cache")

load_dotenv(os.path.join(_PROJECT_DIR, ".env"))

scope = "user-library-read user-top-read"

sp = spotipy.Spotify(
    auth_manager=SpotifyOAuth(
        client_id=os.getenv("SPOTIPY_CLIENT_ID"),
        client_secret=os.getenv("SPOTIPY_CLIENT_SECRET"),
        redirect_uri="http://127.0.0.1:9090/callback",
        scope=scope,
        cache_handler=CacheFileHandler(cache_path=_CACHE_PATH),
    )
)

results = sp.current_user_saved_tracks(limit=5)
for item in results['items']:
    track = item['track']
    print(f"{track['artists'][0]['name']} – {track['name']}")
