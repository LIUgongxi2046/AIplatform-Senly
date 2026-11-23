import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[3]))

from tests.acceptance.fulfillment_support import (
    FulfillmentEnvironment,
    build_fulfillment_environment,
)


def database_url() -> str:
    url = os.environ.get("SENLY_FULFILLMENT_DATABASE_URL") or os.environ.get(
        "SENLY_OPERATIONS_DATABASE_URL"
    )
    if not url:
        raise RuntimeError("需要设置 SENLY_FULFILLMENT_DATABASE_URL 指向本窗口数据库实例")
    os.environ["SENLY_FULFILLMENT_DATABASE_URL"] = url
    return url


@pytest.fixture
def fulfillment_environment() -> Iterator[FulfillmentEnvironment]:
    database_url()
    environment = build_fulfillment_environment()
    yield environment
    environment.engine.dispose()
