from click.testing import CliRunner

from mockapi.cli import main
from mockapi.spec import build_resource_spec, find_route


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
