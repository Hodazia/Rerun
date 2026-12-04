import typer
from rich.console import Console

app = typer.Typer(
    name="rerun",
    help="API behavioral regression testing and traffic replay enginer.",
    no_args_is_help=True,
)

console = Console()


@app.command()
def version():
    """Display the ReRun version."""
    console.print("[bold green]ReRun v0.1.0[/bold green]")


@app.command()
def info():
    """Display information about ReRun."""
    console.print("[bold]ReRun[/bold] - API Behavioral Regression Testing Engine")
    console.print("Local-first API traffic recording and replay.")
