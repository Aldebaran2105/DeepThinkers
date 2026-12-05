from typing import Protocol


class PeopleCounterProvider(Protocol):
    async def health(self) -> bool: ...
