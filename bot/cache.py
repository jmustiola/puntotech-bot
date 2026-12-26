import asyncio
from collections import deque


# NOTE: Cache simple en memoria para el proyecto.
class MyCache:
    def __init__(self, cooldown_seconds: int) -> None:
        self.cooldown_seconds = cooldown_seconds
        self._card_cooldowns: dict[int, float] = {}
        self._contribute_cooldowns: dict[int, float] = {}
        self._seen_updates: deque[int] = deque(maxlen=200)
        self._text_cache: dict[str, tuple[str, float]] = {}
        self._text_cache_locks: dict[str, asyncio.Lock] = {}

    def get_last_used(self, user_id: int) -> float | None:
        return self._card_cooldowns.get(user_id)

    def set_cooldown(self, user_id: int, now: float) -> None:
        self._card_cooldowns[user_id] = now

    def pop_cooldown(self, user_id: int) -> float | None:
        return self._card_cooldowns.pop(user_id, None)

    def prune_cooldowns(self, now: float) -> None:
        expired = [
            user_id
            for user_id, last_used in self._card_cooldowns.items()
            if now - last_used >= self.cooldown_seconds
        ]
        for user_id in expired:
            del self._card_cooldowns[user_id]

    def get_contribute_last_used(self, chat_id: int) -> float | None:
        return self._contribute_cooldowns.get(chat_id)

    def set_contribute_cooldown(self, chat_id: int, now: float) -> None:
        self._contribute_cooldowns[chat_id] = now

    def pop_contribute_cooldown(self, chat_id: int) -> float | None:
        return self._contribute_cooldowns.pop(chat_id, None)

    def prune_contribute_cooldowns(self, now: float, cooldown_seconds: int) -> None:
        expired = [
            chat_id
            for chat_id, last_used in self._contribute_cooldowns.items()
            if now - last_used >= cooldown_seconds
        ]
        for chat_id in expired:
            del self._contribute_cooldowns[chat_id]

    def is_duplicate_update(self, update_id: int) -> bool:
        if update_id in self._seen_updates:
            return True
        self._seen_updates.append(update_id)
        return False
    
    def get_text_cache(self, key: str) -> tuple[str, float] | None:
        return self._text_cache.get(key)

    def set_text_cache(self, key: str, value: str, expires_at: float) -> None:
        self._text_cache[key] = (value, expires_at)

    def get_text_cache_lock(self, key: str) -> asyncio.Lock:
        lock = self._text_cache_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._text_cache_locks[key] = lock
        return lock
