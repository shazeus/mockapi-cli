from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import click
import yaml
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

from . import __version__
from .fake import generate_records, parse_field_specs, render_value
from .openapi import build_openapi
from .server import create_app
from .spec import (
    SpecError,
    build_resource_spec,
    find_route,
    load_spec,
    normalize_spec,
    save_spec,
    validate_spec,
)

console = Console()


def _fail(message: str) -> None:
    raise click.ClickException(message)


def _write_data(data: dict[str, Any], output: str | None, as_yaml: bool = False) -> None:
    if as_yaml:
        rendered = yaml.safe_dump(data, sort_keys=False)
    else:
        rendered = json.dumps(data, indent=2) + "\n"

    if output:
        Path(output).write_text(rendered, encoding="utf-8")
        console.print(f"[green]Wrote[/green] {output}")
    else:
        syntax = Syntax(rendered.rstrip(), "yaml" if as_yaml else "json", word_wrap=True)
        console.print(syntax)


def _load_body(body: str | None) -> dict[str, Any]:
    if not body:
        return {}
    if body.startswith("@"):
        text = Path(body[1:]).read_text(encoding="utf-8")
    else:
        text = body
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        _fail(f"Request body must be valid JSON: {exc}")
    if not isinstance(data, dict):
        _fail("Request body must be a JSON object.")
    return data


def _parse_pairs(values: tuple[str, ...], label: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for value in values:
        if "=" not in value:
            _fail(f"{label} must use key=value syntax: {value}")
        key, item = value.split("=", 1)
        parsed[key] = item
    return parsed


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="mockapi")
def main() -> None:
    """Generate and run local mock APIs from small JSON/YAML specs."""


@main.command()
@click.argument("path", default="mockapi.yaml")
@click.option("--resource", "-r", default="users", show_default=True, help="Starter REST resource.")
@click.option("--force", is_flag=True, help="Overwrite an existing spec file.")
def init(path: str, resource: str, force: bool) -> None:
    """Create a starter mock API spec."""
    output = Path(path)
    if output.exists() and not force:
        _fail(f"{output} already exists. Use --force to overwrite it.")
    spec = build_resource_spec(resource=resource, fields=(), count=3)
    save_spec(spec, output)
    console.print(Panel.fit(f"[bold green]Created[/bold green] {output}\nRun: mockapi serve {output}", title="MockAPI"))


@main.command()
@click.argument("output", default="mockapi.yaml")
@click.option("--resource", "-r", default="users", show_default=True, help="Resource name, for example users or orders.")
@click.option("--field", "fields", multiple=True, help="Field in name:kind form. Example: email:email")
@click.option("--count", "-n", default=5, show_default=True, type=click.IntRange(1, 500), help="Records for list endpoints.")
@click.option("--name", help="API display name.")
@click.option("--force", is_flag=True, help="Overwrite an existing output file.")
def generate(output: str, resource: str, fields: tuple[str, ...], count: int, name: str | None, force: bool) -> None:
    """Generate a REST-style mock API spec."""
    target = Path(output)
    if target.exists() and not force:
        _fail(f"{target} already exists. Use --force to overwrite it.")
    try:
        spec = build_resource_spec(resource=resource, fields=fields, count=count, name=name)
    except (SpecError, ValueError) as exc:
        _fail(str(exc))
    save_spec(spec, target)
    console.print(f"[green]Generated[/green] {target} with {len(spec['routes'])} routes.")


@main.command(name="inspect")
@click.argument("spec_file")
def inspect_spec(spec_file: str) -> None:
    """Show routes and metadata for a mock API spec."""
    try:
        spec = load_spec(spec_file)
    except SpecError as exc:
        _fail(str(exc))

    console.print(Panel.fit(f"[bold]{spec['name']}[/bold]\nVersion: {spec['version']}\nRoutes: {len(spec['routes'])}", title="Spec"))

    table = Table(title="Routes")
    table.add_column("Method", style="cyan", no_wrap=True)
    table.add_column("Path", style="magenta")
    table.add_column("Status", justify="right")
    table.add_column("Response")
    for route in spec["routes"]:
        response = route.get("response")
        if isinstance(response, list):
            summary = f"array[{len(response)}]"
        elif isinstance(response, dict):
            summary = f"object({len(response)})"
        elif response is None:
            summary = "empty"
        else:
            summary = type(response).__name__
        table.add_row(route["method"], route["path"], str(route["status"]), summary)
    console.print(table)


@main.command()
@click.argument("spec_file")
def validate(spec_file: str) -> None:
    """Validate a mock API spec."""
    try:
        spec = load_spec(spec_file)
    except SpecError as exc:
        _fail(str(exc))
    errors, warnings = validate_spec(spec)
    if errors:
        for error in errors:
            console.print(f"[red]error[/red] {error}")
        raise click.ClickException(f"{len(errors)} validation error(s).")
    for warning in warnings:
        console.print(f"[yellow]warning[/yellow] {warning}")
    console.print(f"[green]Valid spec[/green] {spec_file} ({len(spec['routes'])} routes)")


@main.command()
@click.argument("spec_file")
@click.option("--host", default="127.0.0.1", show_default=True)
@click.option("--port", default=8080, show_default=True, type=int)
@click.option("--debug", is_flag=True, help="Enable Flask debug mode.")
def serve(spec_file: str, host: str, port: int, debug: bool) -> None:
    """Start a local Flask mock API server."""
    try:
        spec = load_spec(spec_file)
        app = create_app(spec)
    except (SpecError, ValueError) as exc:
        _fail(str(exc))

    console.print(Panel.fit(f"[bold green]{spec['name']}[/bold green]\nhttp://{host}:{port}\nMetadata: /__mockapi", title="Serving"))
    app.run(host=host, port=port, debug=debug)


@main.command()
@click.argument("resource", default="items")
@click.option("--field", "fields", multiple=True, help="Field in name:kind form.")
@click.option("--count", "-n", default=5, show_default=True, type=click.IntRange(1, 500))
@click.option("--format", "output_format", type=click.Choice(["json", "table"]), default="json", show_default=True)
def sample(resource: str, fields: tuple[str, ...], count: int, output_format: str) -> None:
    """Generate sample JSON records for a resource."""
    try:
        parsed = parse_field_specs(fields)
    except ValueError as exc:
        _fail(str(exc))
    records = generate_records(parsed, count)

    if output_format == "table":
        table = Table(title=f"{resource} sample")
        for field, _ in parsed:
            table.add_column(field)
        for record in records:
            table.add_row(*(str(record.get(field, "")) for field, _ in parsed))
        console.print(table)
    else:
        console.print(Syntax(json.dumps(records, indent=2), "json", word_wrap=True))


@main.command()
@click.argument("spec_file")
@click.option("--output", "-o", help="Write OpenAPI document to a file.")
@click.option("--yaml", "as_yaml", is_flag=True, help="Render YAML instead of JSON.")
def openapi(spec_file: str, output: str | None, as_yaml: bool) -> None:
    """Export a mock spec as an OpenAPI 3 document."""
    try:
        spec = load_spec(spec_file)
    except SpecError as exc:
        _fail(str(exc))
    document = build_openapi(spec)
    if output and Path(output).suffix.lower() in {".yaml", ".yml"}:
        as_yaml = True
    _write_data(document, output, as_yaml=as_yaml)


@main.command(name="export")
@click.argument("spec_file")
@click.option("--to", "target_format", type=click.Choice(["json", "yaml"]), required=True, help="Output format.")
@click.option("--output", "-o", help="Output path. Defaults to stdout.")
def export_spec(spec_file: str, target_format: str, output: str | None) -> None:
    """Normalize and convert a mock API spec."""
    try:
        spec = normalize_spec(load_spec(spec_file))
    except SpecError as exc:
        _fail(str(exc))
    _write_data(spec, output, as_yaml=target_format == "yaml")


@main.command()
@click.argument("spec_file")
@click.argument("method")
@click.argument("path")
@click.option("--query", multiple=True, help="Query parameter in key=value form.")
@click.option("--header", multiple=True, help="Request header in key=value form.")
@click.option("--body", help="JSON object or @path for request body.")
def request(spec_file: str, method: str, path: str, query: tuple[str, ...], header: tuple[str, ...], body: str | None) -> None:
    """Preview the response for a route without starting the server."""
    try:
        spec = load_spec(spec_file)
    except SpecError as exc:
        _fail(str(exc))

    match = find_route(spec, method, path)
    if not match:
        _fail(f"No route matched {method.upper()} {path}")

    route, path_params = match
    context = {
        "body": _load_body(body),
        "headers": _parse_pairs(header, "Header"),
        "method": method.upper(),
        "path": path_params,
        "query": _parse_pairs(query, "Query"),
        "url": path,
    }
    response = render_value(route.get("response"), context)
    console.print(f"[bold]{route['method']} {route['path']}[/bold] -> [green]{route['status']}[/green]")
    if response is not None:
        console.print(Syntax(json.dumps(response, indent=2, default=str), "json", word_wrap=True))

