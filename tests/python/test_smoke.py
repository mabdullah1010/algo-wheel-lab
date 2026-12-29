import sys


def test_python_version_is_supported():
    assert (3, 11) <= sys.version_info[:2] < (3, 13)
