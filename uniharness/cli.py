"""Terminal front-end. Same agent, same skills; math shows as raw LaTeX."""

from __future__ import annotations

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

from .agent import Agent
from .session import Session


def run_cli(cfg, llm, brain_llm=None) -> None:
    console = Console()
    sessions = Session.list(cfg.sessions_dir, limit=1)
    agent = Agent(cfg, llm, brain_llm=brain_llm)
    if sessions and not sessions[0]["ended"]:
        if console.input(f"Resume “{sessions[0]['title']}”? [Y/n] ").strip().lower() != "n":
            agent = Agent(cfg, llm, Session.load(cfg.sessions_dir, sessions[0]["id"]), brain_llm)
    console.print(Panel("UniHarness · type /help for commands · Ctrl-D to quit", style="cyan"))
    while True:
        try:
            st = agent.session
            prompt = f"[{st.course or '-'}{' · ' + st.skill if st.skill else ''}] › "
            text = console.input(prompt)
        except (EOFError, KeyboardInterrupt):
            console.print("\nSaved. Bye!")
            return
        buf = ""
        with console.status("thinking…") as status:
            for ev in agent.send(text):
                if ev["type"] == "text":
                    buf += ev["text"]
                elif ev["type"] == "tool_start":
                    status.update(ev["label"] + "…")
                elif ev["type"] == "tool_end":
                    if buf.strip():
                        console.print(Markdown(buf))
                        buf = ""
                    mark = "✓" if ev["ok"] else "✗"
                    console.print(f"  [dim]{mark} {ev.get('summary', '')}[/dim]")
                    for img in ev.get("images", []):
                        console.print(f"  [dim]plot: {cfg.sessions_dir}/{img.split('/files/')[1].replace('/', '_files/', 1)}[/dim]")
                elif ev["type"] == "error":
                    console.print(f"[red]{ev['message']}[/red]")
        if buf.strip():
            console.print(Markdown(buf))
