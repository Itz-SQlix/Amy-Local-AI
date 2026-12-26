# ui.py
import sys
import os
import time
from rich.console import Console
from rich.live import Live
from rich.text import Text

console = Console()


# -------- CONFIG -------- #
# Set AMY_ANIMATE=0 to disable typing animation.
TYPE_DELAY = float(os.environ.get("AMY_TYPE_DELAY", "0.012"))
CURSOR_CHAR = os.environ.get("AMY_CURSOR", "▌")


# -------- UI FUNCTIONS -------- #

def show_user_message(message: str):
    console.print(f"[bold cyan]You>[/bold cyan] {message}", soft_wrap=True)


def show_amy_message(message: str):
    text = (message or "").strip()
    if not text:
        return

    animate = os.environ.get("AMY_ANIMATE", "1") != "0"
    is_tty = console.is_terminal and sys.stdout.isatty()

    # Non-interactive (pipes/logs): print once, no animation.
    if not animate or not is_tty:
        console.print(f"[bold green]Amy>[/bold green] {text}", soft_wrap=True)
        return

    prefix = Text("Amy> ", style="bold green")
    rendered = ""

    # Typing animation (transient clears the animation frame; we print final text once).
    with Live(console=console, refresh_per_second=60, transient=True) as live:
        for ch in text:
            rendered += ch
            live.update(Text.assemble(prefix, Text(rendered + CURSOR_CHAR)))
            time.sleep(TYPE_DELAY)

    console.print(Text.assemble(prefix, Text(text)), soft_wrap=True)


def show_system_message(message: str):
    console.print(f"[dim yellow]• {message}[/dim yellow]")