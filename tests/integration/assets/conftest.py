import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "acceptance/S008-FR07"))

from test_metering_store import engine
from test_model_directory_export import directory_environment, environment, runtime_engine

from tests.security.test_request_identity import signing_key

__all__ = ["engine", "directory_environment", "environment", "runtime_engine", "signing_key"]


@pytest.fixture
def gateway_engine(engine: Engine) -> Iterator[Engine]:
    gateway = create_engine(engine.url.set(username="senly_fr07_gateway"), hide_parameters=True)
    with gateway.connect() as connection:
        assert connection.scalar(text("SELECT current_user")) == "senly_fr07_gateway"
        assert connection.execute(
            text("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")
        ).one() == (False, False)
    yield gateway
    gateway.dispose()
