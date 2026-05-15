from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml

from .fake import generate_records, parse_field_specs

HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"}


class SpecError(Exception):
    """Raised when a mock API specification cannot be loaded or validated."""


def load_spec(path: str | Path) -> dict[str, Any]:
    spec_path = Path(path)
    if not spec_path.exists():
        raise SpecError(f"Spec file not found: {spec_path}")

    try:
        raw = spec_path.read_text(encoding="utf-8")
        if spec_path.suffix.lower() in {".yaml", ".yml"}:
            data = yaml.safe_load(raw)
        else:
            data = json.loads(raw)
    except (OSError, json.JSONDecodeError, yaml.YAMLError) as exc:
        raise SpecError(f"Could not parse {spec_path}: {exc}") from exc

    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise SpecError("Spec root must be an object.")
    return normalize_spec(data)


def save_spec(spec: dict[str, Any], path: str | Path) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    normalized = normalize_spec(spec)
    if output.suffix.lower() in {".yaml", ".yml"}:
        output.write_text(yaml.safe_dump(normalized, sort_keys=False), encoding="utf-8")
    else:
        output.write_text(json.dumps(normalized, indent=2) + "\n", encoding="utf-8")


def normalize_path(path: str) -> str:
    if not path:
        return "/"
    path = path.strip()
    if not path.startswith("/"):
        path = "/" + path
    if len(path) > 1:
        path = path.rstrip("/")
    return path


def normalize_spec(spec: dict[str, Any]) -> dict[str, Any]:
    normalized = {
        "name": str(spec.get("name") or "MockAPI"),
        "version": str(spec.get("version") or "1.0.0"),
        "base_path": normalize_path(str(spec.get("base_path") or "/")),
        "latency_ms": int(spec.get("latency_ms") or 0),
        "cors": bool(spec.get("cors", True)),
        "routes": [],
    }

    routes = spec.get("routes", [])
    if not isinstance(routes, list):
        raise SpecError("Spec field 'routes' must be a list.")

    for route in routes:
        if not isinstance(route, dict):
            raise SpecError("Each route must be an object.")
        normalized_route = dict(route)
        normalized_route["method"] = str(route.get("method", "GET")).upper()
        normalized_route["path"] = normalize_path(str(route.get("path", "/")))
        normalized_route["status"] = int(route.get("status", 200))
        normalized_route["headers"] = route.get("headers") or {}
        normalized_route.setdefault("response", {})
        normalized["routes"].append(normalized_route)

    return normalized


def validate_spec(spec: dict[str, Any]) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    seen: set[tuple[str, str]] = set()

    if not spec.get("name"):
        errors.append("Missing API name.")

    if not isinstance(spec.get("routes"), list):
        errors.append("Routes must be a list.")
        return errors, warnings

    for index, route in enumerate(spec["routes"], start=1):
        method = str(route.get("method", "")).upper()
        path = str(route.get("path", ""))
        status = route.get("status", 200)
        label = f"route #{index} ({method or '?'} {path or '?'})"

        if method not in HTTP_METHODS:
            errors.append(f"{label}: method must be one of {', '.join(sorted(HTTP_METHODS))}.")
        if not path.startswith("/"):
            errors.append(f"{label}: path must start with '/'.")
        if not isinstance(route.get("headers", {}), dict):
            errors.append(f"{label}: headers must be an object.")
        try:
            numeric_status = int(status)
            if numeric_status < 100 or numeric_status > 599:
                errors.append(f"{label}: status must be between 100 and 599.")
        except (TypeError, ValueError):
            errors.append(f"{label}: status must be an integer.")

        key = (method, normalize_path(path))
        if key in seen:
            errors.append(f"{label}: duplicate route.")
        seen.add(key)

        if "{/" in path or "{}" in path:
            warnings.append(f"{label}: path parameter syntax looks invalid.")

    if not spec["routes"]:
        warnings.append("Spec has no routes.")

    return errors, warnings


def build_resource_spec(
    resource: str,
    fields: tuple[str, ...] | list[str],
    count: int,
    name: str | None = None,
) -> dict[str, Any]:
    resource = resource.strip("/ ").lower().replace(" ", "-")
    if not resource:
        raise SpecError("Resource name cannot be empty.")

    parsed_fields = parse_field_specs(fields)
    records = generate_records(parsed_fields, count)
    first = records[0] if records else {}
    field_kinds = {name: kind for name, kind in parsed_fields}
    created = {
        key: (f"{{{{ body.{key}:{field_kinds.get(key, 'word')} }}}}" if key != "id" else "{{ id }}")
        for key in first.keys()
    }
    updated = {
        key: (f"{{{{ body.{key}:{field_kinds.get(key, 'word')} }}}}" if key != "id" else "{{ path.id }}")
        for key in first.keys()
    }

    return {
        "name": name or f"{resource.title()} Mock API",
        "version": "1.0.0",
        "base_path": "/",
        "latency_ms": 0,
        "cors": True,
        "routes": [
            {
                "method": "GET",
                "path": f"/{resource}",
                "status": 200,
                "response": records,
            },
            {
                "method": "GET",
                "path": f"/{resource}/{{id}}",
                "status": 200,
                "response": first | {"id": "{{ path.id }}"} if first else {"id": "{{ path.id }}"},
            },
            {
                "method": "POST",
                "path": f"/{resource}",
                "status": 201,
                "response": created or {"id": "{{ id }}"},
            },
            {
                "method": "PUT",
                "path": f"/{resource}/{{id}}",
                "status": 200,
                "response": updated or {"id": "{{ path.id }}"},
            },
            {
                "method": "PATCH",
                "path": f"/{resource}/{{id}}",
                "status": 200,
                "response": updated or {"id": "{{ path.id }}"},
            },
            {
                "method": "DELETE",
                "path": f"/{resource}/{{id}}",
                "status": 204,
                "response": None,
            },
        ],
    }


def route_to_flask(path: str) -> str:
    return re.sub(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}", r"<\1>", normalize_path(path))


def route_to_regex(path: str) -> re.Pattern[str]:
    pattern = re.escape(normalize_path(path))
    pattern = re.sub(r"\\\{([a-zA-Z_][a-zA-Z0-9_]*)\\\}", r"(?P<\1>[^/]+)", pattern)
    return re.compile(f"^{pattern}$")


def find_route(spec: dict[str, Any], method: str, path: str) -> tuple[dict[str, Any], dict[str, str]] | None:
    target = normalize_path(path)
    method = method.upper()
    for route in spec.get("routes", []):
        if str(route.get("method", "")).upper() != method:
            continue
        match = route_to_regex(str(route.get("path", "/"))).match(target)
        if match:
            return route, match.groupdict()
    return None
