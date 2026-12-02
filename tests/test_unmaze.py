"""Run the full suite with the historical tests.test_unmaze entry point."""

from pathlib import Path
import unittest


def load_tests(loader, tests, pattern):
    if pattern is not None:
        return tests  # Discovery already collects the feature modules.
    directory = Path(__file__).resolve().parent
    return loader.discover(str(directory), top_level_dir=str(directory.parent))


if __name__ == "__main__":
    unittest.main()
