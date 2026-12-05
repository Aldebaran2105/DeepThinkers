import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.postgres import Base, get_db
from app.core.config import settings
from app.main import app
from app.modules import models  # noqa: F401


@pytest.fixture
def client():
    original_origins = settings.cors_origins
    original_cookie_secure = settings.cookie_secure
    settings.cors_origins = ["http://localhost:3000", "http://localhost:5173"]
    settings.cookie_secure = False
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, expire_on_commit=False)

    def override_db():
        with test_session() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as test_client:
        yield test_client, test_session
    app.dependency_overrides.clear()
    settings.cors_origins = original_origins
    settings.cookie_secure = original_cookie_secure
    Base.metadata.drop_all(engine)
    engine.dispose()
