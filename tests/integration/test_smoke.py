import pytest

pytestmark = pytest.mark.integration


def test_package_imports():
    import app  # noqa: F401
