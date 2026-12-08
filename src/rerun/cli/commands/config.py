import typer
import yaml  # type: ignore[import-untyped]
from rich.console import Console
from rich.syntax import Syntax

from rerun.config.discovery import load_project_config
from rerun.config.exceptions import ConfigError

config_app = typer.Typer(
    name="config",
    help="Manage ReRun configuration.",
)


console = Console()


@config_app.command("show")
def show_config() -> None:
    """Display the current project's configuration."""

    try:
        config = load_project_config()

        serialized = yaml.safe_dump(
            config.model_dump(mode="json"),
            sort_keys=False,
            allow_unicode=True,
        )

        syntax = Syntax(
            serialized,
            "yaml",
            theme="monokai",
            line_numbers=True,
        )

        console.print(syntax)

    except ConfigError as exc:
        console.print(f"[bold red]Configuration error:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc