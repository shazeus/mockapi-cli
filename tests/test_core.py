from click.testing import CliRunner

from mockapi.cli import main
from mockapi.spec import build_resource_spec, find_route
from mockapi.server import create_app


def test_resource_spec_contains_crud_routes():
    spec = build_resource_spec("users", ("id:id", "email:email"), 2)
    assert len(spec["routes"]) == 6
    assert find_route(spec, "GET", "/users/1")


def test_generate_validate_and_request(tmp_path):
    runner = CliRunner()
    spec_path = tmp_path / "api.yaml"
    result = runner.invoke(main, ["generate", str(spec_path), "--resource", "users", "--field", "email:email"])
    assert result.exit_code == 0

    result = runner.invoke(main, ["validate", str(spec_path)])
    assert result.exit_code == 0

    result = runner.invoke(main, ["request", str(spec_path), "GET", "/users/1"])
    assert result.exit_code == 0
    assert "200" in result.output


def test_server_applies_spec_base_path_and_latency():
    spec = {
        "name": "Prefixed API",
        "version": "1.0.0",
        "base_path": "/api",
        "latency_ms": 25,
        "routes": [
            {
                "method": "GET",
                "path": "/users/{id}",
                "status": 200,
                "response": {"id": "{{ path.id }}"},
            }
        ],
    }

    app = create_app(spec)
    client = app.test_client()

    prefixed = client.get("/api/users/42")
    unprefixed = client.get("/users/42")

    assert prefixed.status_code == 200
    assert prefixed.get_json() == {"id": "42"}
    assert unprefixed.status_code == 404
