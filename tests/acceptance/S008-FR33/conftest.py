import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from tests.acceptance.adoption_support import AdoptionEnvironment, build_environment


@pytest.fixture
def adoption_environment() -> Iterator[AdoptionEnvironment]:
    environment = build_environment()
    yield environment
    environment.engine.dispose()
