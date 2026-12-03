"""Usage of a /buildquiz run: tokens per phase, read from the run's own Claude Code session logs.

Usage: python usage.py [<project root>] [--session ID]
The project root defaults to the current folder, the session to the newest log of that project.
Reads ~/.claude/projects/<project>/<session>.jsonl and <session>/subagents/agent-*.jsonl; local and read-only.
Phases come from the subagents' descriptions (Transcribe ..., Write ..., Review ...); the main session is "main".
"""
import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

PHASES = ("main", "transcribe", "write", "review", "other")
WEIGHTS = {"fresh": 1, "cache_write": 1.25, "cache_read": 0.1, "output": 5}  # x the model's input price
# Anthropic API list price of input tokens, $ per million, by model id prefix (first match wins).
INPUT_PRICES = (("claude-opus-5-5", 4.0), ("claude-opus", 5.0), ("claude-sonnet-5", 2.0), ("claude-sonnet", 3.0),
                ("claude-haiku-5", 0.1), ("claude-haiku", 1.0), ("claude-fable-5-2", 8.0),
                ("claude-mythos-5-2", 8.0), ("claude-fable", 10.0), ("claude-mythos", 10.0))
DEFAULT_PRICE = 2.0  # an unknown model counts as a Sonnet


def input_price(model: str) -> float:
    return next((p for prefix, p in INPUT_PRICES if model.startswith(prefix)), DEFAULT_PRICE)
USAGE_FIELDS = {"fresh": "input_tokens", "cache_write": "cache_creation_input_tokens",
                "cache_read": "cache_read_input_tokens", "output": "output_tokens"}
SYNTHETIC = "<synthetic>"


@dataclass
class Phase:
    agents: int = 0
    calls: int = 0
    fresh: int = 0
    cache_write: int = 0
    cache_read: int = 0
    output: int = 0
    models: set[str] = field(default_factory=set)
    dollars: float | None = None  # summed per message at its own model's price; None: estimate from the totals

    def weighted(self) -> float:
        return sum(getattr(self, k) * w for k, w in WEIGHTS.items())

    def cost(self) -> float:
        """Estimated $ at API list prices."""
        if self.dollars is not None:
            return self.dollars
        price = max((input_price(m) for m in self.models), default=DEFAULT_PRICE)
        return self.weighted() * price / 1_000_000


def project_log_dir(root: Path, home: Path | None = None) -> Path:
    """The Claude Code log folder of a project root; folder names are matched without regard to case."""
    projects = (home or Path.home()) / ".claude" / "projects"
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(root))
    if projects.is_dir():
        for d in projects.iterdir():
            if d.is_dir() and d.name.lower() == slug.lower():
                return d
    raise FileNotFoundError(f"no Claude Code log folder {projects / slug}")


def _messages(log: Path) -> dict[str, dict]:
    """Assistant messages by id: the logs repeat a message once per content block, so each id counts once."""
    out = {}
    with open(log, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            m = row.get("message") if isinstance(row, dict) else None
            if row.get("type") == "assistant" and isinstance(m, dict) and m.get("id") \
                    and isinstance(m.get("usage"), dict) and m.get("model") != SYNTHETIC:
                out[m["id"]] = m
    return out


def _add(phase: Phase, log: Path) -> None:
    for m in _messages(log).values():
        model = m.get("model") or "?"
        phase.calls += 1
        phase.models.add(model)
        one = Phase()
        for k, name in USAGE_FIELDS.items():
            v = m["usage"].get(name)
            v = v if isinstance(v, int) else 0
            setattr(phase, k, getattr(phase, k) + v)
            setattr(one, k, v)
        phase.dollars = (phase.dollars or 0.0) + one.weighted() * input_price(model) / 1_000_000


def _phase_of(meta: Path) -> str:
    try:
        desc = json.loads(meta.read_text(encoding="utf-8")).get("description") or ""
    except (OSError, ValueError, AttributeError):
        return "other"
    word = desc.split()[0].lower() if desc.split() else ""
    return word if word in ("transcribe", "write", "review") else "other"


def session_usage(log: Path) -> dict[str, Phase]:
    """Tokens per phase of one session: the main log plus its subagents' logs."""
    phases = {"main": Phase()}
    _add(phases["main"], log)
    sub = log.with_suffix("") / "subagents"
    for agent in sorted(sub.glob("agent-*.jsonl")) if sub.is_dir() else []:
        name = _phase_of(agent.with_name(agent.stem + ".meta.json"))
        phase = phases.setdefault(name, Phase())
        phase.agents += 1
        _add(phase, agent)
    return {k: phases[k] for k in PHASES if k in phases}


def _n(v: int) -> str:
    if v >= 1_000_000:
        return f"{v / 1_000_000:.1f}M"
    if v >= 1_000:
        return f"{round(v / 1_000)}k"
    return str(v)


def _line(name: str, p: Phase, total: float) -> str:
    models = ", ".join(sorted(m.removeprefix("claude-") for m in p.models)) or "-"
    share = round(100 * p.cost() / total) if total else 0
    agents = f"{p.agents} agents, " if name not in ("main", "total") else ""
    return (f"{name:<10} {share:>3} %  {agents}{p.calls} calls ({models}); input {_n(p.fresh)}, "
            f"cache write {_n(p.cache_write)}, cache read {_n(p.cache_read)}, output {_n(p.output)}")


def report(phases: dict[str, Phase]) -> str:
    total = Phase(dollars=0.0)
    for p in phases.values():
        for k in ("agents", "calls", *WEIGHTS):
            setattr(total, k, getattr(total, k) + getattr(p, k))
        total.models |= p.models
        total.dollars += p.cost()
    lines = [_line(name, p, total.dollars) for name, p in phases.items()]
    lines.append(_line("total", total, total.dollars) + f"; {total.agents} agents; about ${total.dollars:.2f}")
    lines.append("Shares and the $ figure are an estimate at Anthropic API list prices, per model (input 1, cache "
                 "write 1.25, cache read 0.1, output 5 x the model's input price), not the plan's own usage-limit "
                 "accounting. Compare runs by the $ figure.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Tokens per phase of a /buildquiz run, from its session logs.")
    ap.add_argument("root", nargs="?", type=Path, default=Path("."), help="project root (default: current folder)")
    ap.add_argument("--session", help="session id (default: the newest session of the project)")
    a = ap.parse_args(argv)
    try:
        folder = project_log_dir(a.root.resolve())
    except FileNotFoundError as e:
        print(f"ERROR {e}")
        return 1
    if a.session:
        log = folder / f"{a.session}.jsonl"
        if not log.is_file():
            print(f"ERROR no session log {log}")
            return 1
    else:
        logs = sorted(folder.glob("*.jsonl"), key=lambda p: p.stat().st_mtime)
        if not logs:
            print(f"ERROR no session log in {folder}")
            return 1
        log = logs[-1]
    print(f"session {log.stem}")
    print(report(session_usage(log)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
