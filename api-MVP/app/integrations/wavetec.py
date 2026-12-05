from typing import Protocol


class WavetecProvider(Protocol):
    async def health(self) -> bool: ...


class MockWavetecProvider:
    """Deterministic contract mock; not an official Wavetec API client."""

    async def health(self) -> bool:
        return True

    def telemetry(self, *, waiting_tickets: int, active_services: int) -> dict:
        return {"waiting_tickets": waiting_tickets, "active_services": active_services,
                "virtual_tickets": 0, "completed_tickets": 0,
                "average_wait_seconds": None, "average_service_seconds": None,
                "active_desks": active_services, "source": "simulated"}


class WavetecClient:
    """Adapter boundary for a future vendor client; never claims live connectivity."""

    def __init__(self, *, base_url: str | None = None):
        self.base_url = base_url

    async def health(self) -> bool:
        return False
