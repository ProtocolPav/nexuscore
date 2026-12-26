import sys

import pytest


def test() -> None:
    """Runs the tests. Anything after `uv run test` is passed on to pytest."""
    sys.exit(pytest.main(sys.argv[1:]))
