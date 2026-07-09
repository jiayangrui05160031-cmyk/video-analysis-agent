"""pytest 配置: 自动加 src 到 sys.path"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest


def pytest_addoption(parser):
    parser.addoption(
        "--run-integration",
        action="store_true",
        default=False,
        help="run tests that access public video platforms",
    )


def pytest_collection_modifyitems(config, items):
    if config.getoption("--run-integration"):
        return
    skip = pytest.mark.skip(reason="requires --run-integration and real network")
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(skip)
