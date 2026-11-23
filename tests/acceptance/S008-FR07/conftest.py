import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

sys.path.insert(0, str(Path(__file__).parents[3]))

from test_metering_store import engine
from test_provider import provider_server

from tests.security.test_request_identity import environment, signing_key

__all__ = ["engine", "environment", "gateway_engine", "provider_server", "signing_key"]


@pytest.fixture
def gateway_engine(engine: Engine) -> Iterator[Engine]:
    gateway = create_engine(engine.url.set(username="senly_fr07_gateway"), hide_parameters=True)
    with gateway.connect() as connection:
        assert connection.scalar(text("SELECT current_user")) == "senly_fr07_gateway"
        role = connection.execute(
            text("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")
        ).one()
        assert not role.rolsuper and not role.rolbypassrls
    yield gateway
    gateway.dispose()
