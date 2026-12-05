import asyncio

from app.integrations.wavetec import MockWavetecProvider


def test_wavetec_mock_is_explicitly_simulated():
    provider = MockWavetecProvider()
    assert asyncio.run(provider.health())
    data = provider.telemetry(waiting_tickets=4, active_services=3)
    assert data["waiting_tickets"] == 4
    assert data["source"] == "simulated"
    assert data["average_wait_seconds"] is None
