"""Pre-v1 tests for src/vaa_legacy. Every test under tests/legacy gets the `legacy` marker (the hook sees all items, hence the path filter). Run one file per process."""
import pytest


def pytest_collection_modifyitems(config, items):
    for item in items:
        if "tests/legacy/" in item.nodeid.replace("\\", "/"):
            item.add_marker(pytest.mark.legacy)
