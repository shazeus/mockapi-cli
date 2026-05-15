from __future__ import annotations

from typing import Any


def _path_to_openapi(path: str) -> str:
    return path


def _schema_for(value: Any) -> dict[str, Any]:
    if isinstance(value, bool):
        return {"type": "boolean"}
    if isinstance(value, int):
        return {"type": "integer"}
    if isinstance(value, float):
        return {"type": "number"}
    if isinstance(value, str):
        return {"type": "string"}
    if isinstance(value, list):
        item_schema = _schema_for(value[0]) if value else {}
        return {"type": "array", "items": item_schema}
    if isinstance(value, dict):
        return {
            "type": "object",
            "properties": {str(key): _schema_for(item) for key, item in value.items()},
        }
    return {}


def build_openapi(spec: dict[str, Any]) -> dict[str, Any]:
    document: dict[str, Any] = {
        "openapi": "3.0.3",
        "info": {
            "title": spec.get("name", "MockAPI"),
            "version": spec.get("version", "1.0.0"),
        },
        "paths": {},
    }

    for route in spec.get("routes", []):
        path = _path_to_openapi(route["path"])
        method = route["method"].lower()
        document["paths"].setdefault(path, {})
        response_body = route.get("response")
        content = {}
        if response_body is not None:
            content = {
                "application/json": {
                    "schema": _schema_for(response_body),
                    "example": response_body,
                }
            }
        document["paths"][path][method] = {
            "summary": f"Mock {route['method']} {route['path']}",
            "responses": {
                str(route.get("status", 200)): {
                    "description": "Mock response",
                    **({"content": content} if content else {}),
                }
            },
        }

    return document

