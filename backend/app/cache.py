import threading

from cachetools import TTLCache

_lock = threading.Lock()

live_matches_cache: TTLCache = TTLCache(maxsize=1, ttl=25)
match_cache: TTLCache = TTLCache(maxsize=500, ttl=25)
player_cache: TTLCache = TTLCache(maxsize=1000, ttl=3600)
series_cache: TTLCache = TTLCache(maxsize=200, ttl=600)
