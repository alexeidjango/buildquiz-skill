import json
import subprocess
import sys
from pathlib import Path

from conftest import ENGINE
from usage import Phase, project_log_dir, report, session_usage


def log(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join((json.dumps(r) if isinstance(r, dict) else r) + "\n" for r in rows), encoding="utf-8")


def msg(mid, model, i=0, cw=0, cr=0, o=0):
    return {"type": "assistant", "message": {"id": mid, "model": model, "role": "assistant", "usage": {
        "input_tokens": i, "cache_creation_input_tokens": cw, "cache_read_input_tokens": cr, "output_tokens": o}}}


def test_session_usage(tmp_path):
    s = tmp_path / "s1.jsonl"
    log(s, [msg("m1", "claude-opus-5-5", 10, 100, 1000, 50), msg("m1", "claude-opus-5-5", 10, 100, 1000, 50)])
    sub = tmp_path / "s1" / "subagents"
    for name, desc, m in (("agent-a", "Write area F questions", msg("w1", "claude-sonnet-5-5", 1, 200, 0, 400)),
                          ("agent-b", "Review area F answers", msg("r1", "claude-sonnet-5-5", 1, 50, 500, 20))):
        log(sub / f"{name}.jsonl", [m, "not json"])
        (sub / f"{name}.meta.json").write_text(json.dumps({"description": desc}), encoding="utf-8")
    p = session_usage(s)
    assert p["main"].calls == 1 and p["main"].output == 50 and p["main"].models == {"claude-opus-5-5"}
    assert p["write"].agents == 1 and p["write"].cache_write == 200 and p["review"].cache_read == 500
    text = report(p)
    assert "write" in text and "review" in text and "%" in text and "estimate" in text


def test_usage_bad_lines_and_no_subagents(tmp_path):
    s = tmp_path / "s.jsonl"
    log(s, ["{broken", msg("m1", "<synthetic>")])
    assert session_usage(s)["main"].models == set()


def test_project_log_dir_case(tmp_path):
    (tmp_path / ".claude" / "projects" / "c--projects-demo").mkdir(parents=True)
    assert project_log_dir(Path(r"C:\Projects\demo"), tmp_path).name == "c--projects-demo"


def test_usage_missing_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path)); monkeypatch.setenv("USERPROFILE", str(tmp_path))
    r = subprocess.run([sys.executable, ENGINE / "usage.py", str(tmp_path / "nowhere")],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 1 and "ERROR" in r.stdout


def test_model_weighs_in_the_share():
    same = dict(fresh=1000, cache_write=0, cache_read=0, output=1000)
    p = {"main": Phase(calls=1, models={"claude-opus-5-5"}, **same),
         "write": Phase(agents=1, calls=1, models={"claude-sonnet-5-5"}, **same)}
    text = report(p)
    assert "main        67 %" in text and "write       33 %" in text, text
    assert "$0.04" in text, text  # opus 1000*4 + 1000*20, sonnet 1000*2 + 1000*10 per million: $0.036
