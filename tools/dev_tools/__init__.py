import sys


def test() -> None:
    """Runs the tests. Anything after `uv run test` is passed on to pytest."""
    import pytest

    sys.exit(pytest.main(sys.argv[1:]))


def reset_db() -> None:
    """Creates the development database again, with test data."""
    from dev_tools.reset import main

    main()
