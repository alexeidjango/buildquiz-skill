"""Bank check: integrity, source citations, pictures, script, book-item coverage, topic coverage, answer
lengths, area caps, simulation size.

Usage: python check.py <quiz-folder> [--config PATH] [--area LETTERS]
Exit 0 only when there are no problems. --area checks only those areas (other areas' files are not imported).
Every topic (terms.py) must be asked by at least min_per_topic questions (quiz.toml, default 2). With
min_per_topic = 0, topics no question asks about are only printed as NOTE lines and never change the exit code.
A single-answer question whose correct option is more than max_answer_length_ratio (default 1.15) times as long
as its longest wrong option (and at least LENGTH_SLACK characters longer) fails: the length gives it away.
"""
import argparse
import re
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from load import Quiz, QuizError, load_quiz  # noqa: E402

LATIN = re.compile(r"[A-Za-zČčĆćŠšĐđŽž]+")
LENGTH_SLACK = 8  # short answers (numbers, single words) may differ by a few characters without a problem


def _question(p: dict, cfg: dict, citation: re.Pattern, seen: set, images: Path) -> list[str]:
    pid = p.get("id", "?")
    problems = []
    opts = p.get("opts") or []
    texts = [o.get("t", "") for o in opts]
    if not 3 <= len(opts) <= 7:
        problems.append(f"{pid}: {len(opts)} options (3 to 7 allowed)")
    if len({t.strip().lower() for t in texts}) != len(texts):
        problems.append(f"{pid}: two options have the same text")
    ok = p.get("ok") or []
    if not ok or any(not 0 <= i < len(opts) for i in ok) or len(set(ok)) >= len(opts):
        problems.append(f"{pid}: correct options {ok} (need at least one correct and one wrong)")
    ratio = cfg["max_answer_length_ratio"]
    if ratio and len(ok) == 1 and 0 <= ok[0] < len(opts) and len(opts) > 1:
        right = len(texts[ok[0]].strip())
        wrong = max(len(t.strip()) for i, t in enumerate(texts) if i != ok[0])
        if right > ratio * wrong and right - wrong >= LENGTH_SLACK:
            problems.append(f"{pid}: the correct option is {right / max(wrong, 1):.2f}x as long as the longest "
                            f"wrong one (more than {ratio}): the length gives the answer away")
    for o in opts:
        why = o.get("why", "")
        if not why.strip():
            problems.append(f"{pid}: empty why for option {o.get('t', '')[:40]!r}")
        elif not p.get("off_source") and not citation.search(why):
            problems.append(f"{pid}: why without a source citation: {why[:60]!r}")
    key = (p.get("q"), p.get("img"))
    if key in seen:
        problems.append(f"{pid}: repeated question (same text and picture): {p.get('q', '')[:60]!r}")
    seen.add(key)
    if p.get("area") not in cfg["areas"]:
        problems.append(f"{pid}: area {p.get('area')!r} is not in [areas]")
    if "code" in p and not isinstance(p["code"], str):
        problems.append(f"{pid}: code must be a string")
    if p.get("img") and not (images / f"{p['img']}.jpg").exists():
        problems.append(f"{pid}: missing picture images/{p['img']}.jpg")
    if cfg["cyrillic_only"]:
        allowed = set(cfg.get("latin_allowed", []))
        fields = [p.get("q", ""), p.get("note", "")] + [s for o in opts for s in (o.get("t", ""), o.get("why", ""))]
        lat = sorted({t for s in fields for t in LATIN.findall(s or "")} - allowed)
        if lat:
            problems.append(f"{pid}: Latin letters in a Cyrillic quiz: {', '.join(lat)}")
    return problems


def check(quiz: Quiz, areas: str | None = None) -> list[str]:
    """One problem per line; an empty list means pass. With areas, coverage is checked only for those areas."""
    cfg = quiz.cfg
    problems = [f"load: {e}" for e in quiz.load_errors]
    citation = re.compile(cfg["citation"])
    seen, ids = set(), set()
    for p in quiz.bank:
        if p.get("id") in ids:
            problems.append(f"{p['id']}: duplicate id")
        ids.add(p.get("id"))
        problems += _question(p, cfg, citation, seen, quiz.folder / "images")

    def in_scope(area):
        return areas is None or (area is not None and area in areas)

    for name, rx in quiz.terms.items():
        if not in_scope(quiz.term_area.get(name)):
            continue
        try:
            re.compile(rx)
        except re.error:
            problems.append(f"terms: {name}: invalid regex {rx!r}")

    need = cfg["min_per_topic"]
    if need:
        for name, (area, ids) in topic_questions(quiz, areas).items():
            if len(ids) < need:
                problems.append(f"terms: {name} ({area or '-'}): asked by {len(ids)} question(s)"
                                + (f" ({', '.join(ids)})" if ids else "") + f", min_per_topic is {need}")

    if quiz.items is not None:
        used = {i for p in quiz.bank for i in p.get("items", [])}
        for i, area in quiz.items.items():
            if in_scope(area) and i not in used:
                problems.append(f"items: {i}: no question covers this book/key item")
        for p in quiz.bank:
            for i in p.get("items", []):
                if i not in quiz.items:
                    problems.append(f"{p['id']}: unknown item id {i!r} (not in ITEMS)")

    if cfg["cyrillic_only"]:
        allowed = set(cfg.get("latin_allowed", []))
        fields = {f: cfg[f] for f in ("title", "heading", "subtitle", "intro", "off_source_label")}
        fields.update({f"areas.{g}": label for g, label in cfg["areas"].items()})
        for field, text in fields.items():
            lat = sorted(set(LATIN.findall(text or "")) - allowed)
            if lat:
                problems.append(f"config: {field}: Latin letters in a Cyrillic quiz: {', '.join(lat)}")

    for g in cfg["areas"]:
        if in_scope(g) and not any(p["area"] == g for p in quiz.bank):
            problems.append(f"config: area {g} ({cfg['areas'][g]}) has no questions")
    for g, n in (cfg["cap"] or {}).items():
        have = sum(p["area"] == g for p in quiz.bank)
        if in_scope(g) and have > n:
            problems.append(f"cap: area {g} has {have} questions, cap {n}")

    if areas is None:
        sim = cfg["simulation"]
        size = sim["count"] if "count" in sim else sum(sim["mix"].values())
        if sim.get("pass_mark") and sim["pass_mark"] > size:
            problems.append(f"config: simulation.pass_mark = {sim['pass_mark']} is more than the {size} questions "
                            "of a simulation, so it can never be passed")
        if "count" in sim and sim["count"] > len(quiz.bank):
            problems.append(f"config: simulation.count = {sim['count']} but the bank has {len(quiz.bank)} questions")
        for g, n in (sim.get("mix") or {}).items():
            have = sum(p["area"] == g for p in quiz.bank)
            if n > have:
                problems.append(f"config: simulation.mix.{g} = {n} but area {g} has {have} questions")
    return problems


def topic_questions(quiz: Quiz, areas: str | None = None) -> dict[str, tuple[str | None, list[str]]]:
    """In-scope topic -> (its area, ids of the questions that ask about it). A question asks about a topic when the
    topic's regex matches its text or one of its correct options; a topic grouped under an area counts only that
    area's questions. Topics with an invalid regex are left out (check() reports them)."""
    out = {}
    for name, rx in quiz.terms.items():
        area = quiz.term_area.get(name)
        if areas is not None and (area is None or area not in areas):
            continue
        try:
            r = re.compile(rx, re.IGNORECASE)
        except re.error:
            continue
        out[name] = (area, [p["id"] for p in quiz.bank
                            if (area is None or p["area"] == area)
                            and (r.search(p["q"]) or any(r.search(p["opts"][i]["t"]) for i in p["ok"]
                                                         if 0 <= i < len(p["opts"])))])
    return out


def notes(quiz: Quiz, areas: str | None = None) -> list[str]:
    """Information only, never a problem. With min_per_topic = 0: the in-scope topics no question asks about
    (topics left out). Otherwise uncovered topics are problems (check()) and there is nothing to note."""
    if quiz.cfg["min_per_topic"]:
        return []
    return [f"terms: {name} ({area or '-'}): not in any question"
            for name, (area, ids) in topic_questions(quiz, areas).items() if not ids]


def summary(quiz: Quiz) -> str:
    per = {g: sum(p["area"] == g for p in quiz.bank) for g in quiz.cfg["areas"]}
    return (f"questions: {len(quiz.bank)} ({', '.join(f'{g}: {n}' for g, n in per.items())})"
            f" | multi: {sum(bool(p.get('multi')) for p in quiz.bank)}"
            f" | off_source: {sum(bool(p.get('off_source')) for p in quiz.bank)}"
            f" | pictures: {sum(bool(p.get('img')) for p in quiz.bank)}"
            f" | terms: {len(quiz.terms)}"
            + (f" | items: {len(quiz.items)}" if quiz.items is not None else ""))


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Check a quiz bank. Exit 0 = no problems.")
    ap.add_argument("folder", type=Path, help="quiz folder (with quiz.toml and bank.py)")
    ap.add_argument("--config", type=Path, help="quiz.toml to use instead of <folder>/quiz.toml")
    ap.add_argument("--area", help="area letters to check, e.g. J or VR (other area files are not imported)")
    a = ap.parse_args(argv)
    try:
        quiz = load_quiz(a.folder, a.config, a.area)
    except QuizError as e:
        print(f"ERROR {e}")
        return 1
    scope = a.area.strip().upper() if a.area is not None else None
    problems = check(quiz, scope)
    print(summary(quiz))
    for n in notes(quiz, scope):
        print(f"NOTE {n}")
    for p in problems:
        print(f"ERROR {p}")
    print("OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
