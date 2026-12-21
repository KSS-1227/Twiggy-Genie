from typing import Annotated

from pydantic import BeforeValidator


def clean(value):
    if type(value) is int:
        return str(value)
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise ValueError("Expected nonempty text")
    return value.strip()


def key(value):
    return " ".join(clean(value).casefold().split())


def labels(values):
    if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
        raise ValueError("Expected a list of labels")
    return sorted({key(v) for v in values})


Labels = Annotated[list[str], BeforeValidator(labels)]


def canonical_allergens(values: list[str]) -> list[str]:
    aliases = {"peanut": "peanuts", "milk": "dairy", "eggs": "egg"}
    return sorted({aliases.get(v, v) for v in values})
