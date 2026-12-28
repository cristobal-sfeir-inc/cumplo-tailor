"""Dictionary utility functions."""

from typing import Any


def update_dictionary(original: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """Merge recursively the new dictionary into the original dictionary overwriting existing values."""
    for key, value in new.items():
        if key in original and isinstance(original[key], dict) and isinstance(value, dict):
            update_dictionary(original[key], value)
            continue

        original[key] = value
    return original
