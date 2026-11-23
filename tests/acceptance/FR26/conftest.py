import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from tests.acceptance.FR26.support import OpportunityEnvironment, build_environment


@pytest.fixture
def opportunity_environment() -> Iterator[OpportunityEnvironment]:
    environment = build_environment()
    yield environment
    environment.engine.dispose()
