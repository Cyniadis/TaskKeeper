from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.deps import Services, build_services, get_services, get_today
from app.main import app
from app.persistence.db import make_engine

TODAY = date(2026, 11, 28)  # samedi


@pytest.fixture
def services() -> Services:
    return build_services(make_engine(None))


@pytest.fixture
def clock() -> dict:
    """Date « d'aujourd'hui » modifiable pendant un test : clock['today'] = …"""
    return {"today": TODAY}


@pytest.fixture
def client(services: Services, clock: dict):
    app.dependency_overrides[get_services] = lambda: services
    app.dependency_overrides[get_today] = lambda: clock["today"]
    yield TestClient(app)
    app.dependency_overrides.clear()
