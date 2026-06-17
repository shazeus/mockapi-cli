from __future__ import annotations

import time
from typing import Any

from flask import Flask, Response, jsonify, make_response, request

from .fake import render_value
from .spec import route_to_flask, validate_spec


def _request_context(path_params: dict[str, Any]) -> dict[str, Any]:
    body: Any
    if request.is_json:
        body = request.get_json(silent=True) or {}
    else:
        body = {}
    return {
        "body": body,
        "headers": dict(request.headers),
        "method": request.method,
        "path": path_params,
        "query": request.args.to_dict(flat=True),
        "url": request.path,
    }


def _build_response(route: dict[str, Any], path_params: dict[str, Any]) -> Response:
    latency_ms = int(route.get("latency_ms", 0))
    if latency_ms > 0:
        time.sleep(latency_ms / 1000)

    status = int(route.get("status", 200))
    headers = dict(route.get("headers") or {})
    body = render_value(route.get("response"), _request_context(path_params))

    if status == 204:
        response = make_response("", status)
    elif isinstance(body, (dict, list)):
        response = make_response(jsonify(body), status)
    elif body is None:
        response = make_response("", status)
    else:
        response = make_response(str(body), status)

    for key, value in headers.items():
        response.headers[str(key)] = str(value)
    return response


def create_app(spec: dict[str, Any]) -> Flask:
    errors, _ = validate_spec(spec)
    if errors:
        raise ValueError("; ".join(errors))

    app = Flask(__name__)
    app.config["MOCKAPI_SPEC"] = spec
    base_path = str(spec.get("base_path") or "/")
    spec_latency_ms = int(spec.get("latency_ms", 0))

    if spec.get("cors", True):
        @app.after_request
        def add_cors_headers(response: Response) -> Response:
            response.headers.setdefault("Access-Control-Allow-Origin", "*")
            response.headers.setdefault("Access-Control-Allow-Headers", "Content-Type, Authorization")
            response.headers.setdefault("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
            return response

    @app.get("/__mockapi")
    def metadata() -> Response:
        routes = [
            {
                "method": route["method"],
                "path": route["path"],
                "status": route["status"],
            }
            for route in spec.get("routes", [])
        ]
        return jsonify(
            {
                "name": spec.get("name"),
                "version": spec.get("version"),
                "routes": routes,
            }
        )

    for index, route in enumerate(spec.get("routes", []), start=1):
        route_path = str(route["path"])
        if base_path == "/":
            full_path = route_path
        elif route_path == "/":
            full_path = base_path
        else:
            full_path = f"{base_path.rstrip('/')}/{route_path.lstrip('/')}"
        rule = route_to_flask(full_path)
        method = route["method"].upper()

        def view_factory(current_route: dict[str, Any]):
            def view(**path_params: Any) -> Response:
                if request.method == "OPTIONS":
                    return make_response("", 204)
                effective_route = dict(current_route)
                effective_route.setdefault("latency_ms", spec_latency_ms)
                return _build_response(effective_route, path_params)

            return view

        app.add_url_rule(
            rule,
            endpoint=f"mockapi_{index}_{method}_{rule}",
            view_func=view_factory(route),
            methods=[method, "OPTIONS"],
        )

    return app
