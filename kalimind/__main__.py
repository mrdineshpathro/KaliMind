"""Allow ``python -m kalimind`` to behave like the ``kalimind`` command."""

from kalimind.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
