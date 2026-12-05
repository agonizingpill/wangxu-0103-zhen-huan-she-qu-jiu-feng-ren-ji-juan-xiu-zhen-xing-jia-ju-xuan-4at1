"""Validated vocabulary and measurements for the sewing repair counter."""
from dataclasses import dataclass
from enum import StrEnum
import re
import unicodedata

from runtime.errors import BusinessError

IDENTIFIER = re.compile(r"[A-Z0-9][A-Z0-9-]{1,39}\Z")
TOKENS = re.compile(r"[a-z0-9]+|[\u3400-\u9fff]", flags=re.I)


class NeedleSystem(StrEnum):
    flat = "flat-130"
    round_short = "round-16"
    round_long = "round-1738"


class FootMount(StrEnum):
    low = "low-shank"
    high = "high-shank"
    clip = "clip"


class Fabric(StrEnum):
    cotton = "cotton"
    denim = "denim"
    linen = "linen"
    mixed = "mixed"


def shape(body, expected, optional=()):
    actual = frozenset(body)
    missing = sorted(set(expected) - actual)
    extras = sorted(actual - set(expected) - set(optional))
    if missing or extras:
        raise BusinessError(f"Intake card fields differ, missing {missing}, unexpected {extras}", 422)


def token(raw, field):
    if not isinstance(raw, str) or not IDENTIFIER.fullmatch(raw):
        raise BusinessError(f"{field} needs a stamped equipment identifier", 422)
    return raw


def wording(raw, field, *, minimum=2, maximum=100):
    if not isinstance(raw, str):
        raise BusinessError(f"{field} needs registered text", 422)
    normalized = raw.strip()
    if not minimum <= len(normalized) <= maximum or any(
        unicodedata.category(char) in {"Cc", "Cs"} for char in normalized
    ):
        raise BusinessError(f"{field} does not contain enough valid text", 422)
    return normalized


def count(raw, field, lower, upper):
    if type(raw) is not int or not lower <= raw <= upper:
        raise BusinessError(f"{field} must be an integer between {lower} and {upper}", 422)
    return raw


def choose(raw, field, valid):
    if not isinstance(raw, str) or raw not in valid:
        raise BusinessError(f"{field} is outside the recognized parts vocabulary", 422)
    return str(raw)


def search_terms(text):
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return tuple(dict.fromkeys(TOKENS.findall(normalized)))


@dataclass(frozen=True)
class MachineFit:
    needle_system: str
    min_shank: int
    max_shank: int
    max_projection: int
    foot_mount: str
    max_foot_width: int

    @classmethod
    def parse(cls, body):
        values = cls(
            choose(body["needle_system"], "needle_system", set(NeedleSystem)),
            count(body["min_shank"], "min_shank", 100, 300),
            count(body["max_shank"], "max_shank", 100, 300),
            count(body["max_projection"], "max_projection", 25, 65),
            choose(body["foot_mount"], "foot_mount", set(FootMount)),
            count(body["max_foot_width"], "max_foot_width", 5, 25),
        )
        if values.max_shank < values.min_shank:
            raise BusinessError("Maximum clamp width must exceed its minimum", 422)
        return values

    @classmethod
    def from_row(cls, row):
        return cls(*(row[field] for field in cls.__dataclass_fields__))
