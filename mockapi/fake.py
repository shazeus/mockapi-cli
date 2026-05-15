from __future__ import annotations

import random
import re
from datetime import datetime, timezone
from typing import Any, Mapping
from uuid import uuid4

from faker import Faker

fake = Faker()

PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.-]+)(?::([^}]+))?\s*\}\}")


FIELD_GENERATORS = {
    "id": lambda: random.randint(1, 100_000),
    "int": lambda: random.randint(1, 10_000),
    "integer": lambda: random.randint(1, 10_000),
    "float": lambda: round(random.uniform(1, 10_000), 2),
    "number": lambda: round(random.uniform(1, 10_000), 2),
    "bool": lambda: random.choice([True, False]),
    "boolean": lambda: random.choice([True, False]),
    "uuid": lambda: str(uuid4()),
    "name": fake.name,
    "first_name": fake.first_name,
    "last_name": fake.last_name,
    "email": fake.email,
    "username": fake.user_name,
    "user_name": fake.user_name,
    "company": fake.company,
    "job": fake.job,
    "phone": fake.phone_number,
    "address": fake.address,
    "city": fake.city,
    "country": fake.country,
    "url": fake.url,
    "word": fake.word,
    "sentence": fake.sentence,
    "paragraph": fake.paragraph,
    "date": lambda: fake.date_this_decade().isoformat(),
    "datetime": lambda: fake.date_time_this_decade(tzinfo=timezone.utc).isoformat(),
    "iso8601": lambda: datetime.now(timezone.utc).isoformat(),
}


DEFAULT_FIELDS = [
    ("id", "id"),
    ("name", "name"),
    ("email", "email"),
    ("active", "bool"),
    ("created_at", "datetime"),
]


def parse_field_specs(fields: tuple[str, ...] | list[str]) -> list[tuple[str, str]]:
    if not fields:
        return DEFAULT_FIELDS.copy()

    parsed: list[tuple[str, str]] = []
    for field in fields:
        if ":" in field:
            name, kind = field.split(":", 1)
        else:
            name, kind = field, field
        name = name.strip()
        kind = kind.strip()
        if not name:
            raise ValueError(f"Invalid field specification: {field!r}")
        parsed.append((name, kind or "word"))
    return parsed


def generate_value(kind: str) -> Any:
    generator = FIELD_GENERATORS.get(kind)
    if generator:
        return generator()

    faker_method = getattr(fake, kind, None)
    if callable(faker_method):
        value = faker_method()
        if isinstance(value, (datetime,)):
            return value.isoformat()
        return value

    return fake.word()


def generate_record(fields: list[tuple[str, str]], index: int | None = None) -> dict[str, Any]:
    record: dict[str, Any] = {}
    for name, kind in fields:
        if kind == "id" and index is not None:
            record[name] = index
        else:
            record[name] = generate_value(kind)
    return record


def generate_records(fields: list[tuple[str, str]], count: int) -> list[dict[str, Any]]:
    return [generate_record(fields, index=i + 1) for i in range(count)]


def _lookup_context(token: str, context: Mapping[str, Any]) -> Any:
    current: Any = context
    for part in token.split("."):
        if isinstance(current, Mapping) and part in current:
            current = current[part]
        else:
            return None
    return current


def render_value(value: Any, context: Mapping[str, Any] | None = None) -> Any:
    context = context or {}
    if isinstance(value, dict):
        return {key: render_value(item, context) for key, item in value.items()}
    if isinstance(value, list):
        return [render_value(item, context) for item in value]
    if not isinstance(value, str):
        return value

    matches = list(PLACEHOLDER_RE.finditer(value))
    if not matches:
        return value

    def resolve(token: str, default: str | None = None) -> Any:
        default = default.strip() if default else None
        context_value = _lookup_context(token, context)
        if context_value is not None:
            return context_value
        if default and (default in FIELD_GENERATORS or hasattr(fake, default)):
            return generate_value(default)
        if token == "now":
            return datetime.now(timezone.utc).isoformat()
        if token in FIELD_GENERATORS or hasattr(fake, token):
            return generate_value(token)
        return default if default is not None else f"{{{{ {token} }}}}"

    if len(matches) == 1 and matches[0].span() == (0, len(value)):
        return resolve(matches[0].group(1), matches[0].group(2))

    rendered = value
    for match in matches:
        replacement = resolve(match.group(1), match.group(2))
        rendered = rendered.replace(match.group(0), str(replacement))
    return rendered
