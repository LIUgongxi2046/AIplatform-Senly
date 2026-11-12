import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--identity-store",
        choices=("memory", "postgres"),
        default="memory",
        help="选择身份开发验证使用的持久记录方式",
    )
