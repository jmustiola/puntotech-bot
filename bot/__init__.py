from .cache import MyCache
from .settings import COOLDOWN_SECONDS

my_cache = MyCache(cooldown_seconds=COOLDOWN_SECONDS)

__all__ = ["MyCache", "my_cache"]
