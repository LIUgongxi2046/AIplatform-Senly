import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[3]))

from tests.acceptance.operations_support import OperationsEnvironment, build_environment


@pytest.fixture
def operations_environment() -> Iterator[OperationsEnvironment]:
    environment = build_environment()
    yield environment
    environment.engine.dispose()
