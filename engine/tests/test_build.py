import html.parser
import io
import json
import re
import subprocess
import sys
import tokenize

import pytest

from conftest import ENGINE, MINI, MINI_CYR, SKILL, copy_quiz
from build import build_html
from load import load_quiz

BUILD = ENGINE / "build.py"
TEMPLATE = (ENGINE / "template.html").read_text(encoding="utf-8") if (ENGINE / "template.html").exists() else ""


def build(folder=MINI):
    quiz = load_quiz(folder)
    return build_html(quiz.cfg, quiz.bank, quiz.folder), quiz


def script(out, name):
    m = re.search(r'<script id="' + name + r'" type="application/json">\n(.*?)\n</script>', out, re.S)
    return json.loads(m.group(1))


def test_no_placeholder_left():
    out, _ = build()
    without_bank = re.sub(r'<script id="(bank|images)".*?</script>', "", out, flags=re.S)
    assert not re.search(r"__[A-Z_]+__", without_bank)


def test_area_buttons():
    out, _ = build()
    group = re.search(r'<div class="choicegrid two" id="areaPick">(.*?)</div>', out, re.S).group(1)
    assert len(re.findall(r"data-val=", group)) == 3
    assert 'data-val="all"' in group and "Prva oblast" in group and "Druga oblast" in group
    assert 'id="cntA"' in group and 'id="cntB"' in group


def test_cfg_json_roundtrip():
    out, _ = build()
    cfg = json.loads(re.search(r"const CFG = (.*?);\n", out).group(1))
    assert cfg["passMark"] == 2 and cfg["count"] == 3 and cfg["mix"] is None
    assert cfg["offSourceLabel"] is None and cfg["language"] == "sr-Latn" and cfg["contentLanguage"] == "sr-Latn"
    assert cfg["storageKey"] == "mini-v1"
    assert cfg["areas"] == {"A": "Prva oblast", "B": "Druga oblast"}


def test_bank_json_roundtrip():
    out, quiz = build()
    assert script(out, "bank") == quiz.bank
    assert len(quiz.bank) == 4


def test_hostile_text_is_escaped(tmp_path):
    quiz = load_quiz(MINI)
    evil = '</script><b>&"'
    p = quiz.bank[-1]
    p["q"] = "Pitanje " + evil
    p["opts"][1]["t"] = "Opcija " + evil
    p["opts"][1]["why"] = "P1 " + evil
    quiz.cfg["intro"] = "a < b & c"
    quiz.cfg["areas"]["B"] = "Druga " + evil
    out = build_html(quiz.cfg, quiz.bank, quiz.folder)
    assert script(out, "bank") == quiz.bank
    assert out.count("</script>") == TEMPLATE.count("</script>")
    assert "</script><b>" not in out
    assert "a &lt; b &amp; c" in out


def test_cli_writes_out(tmp_path):
    out = tmp_path / "x.html"
    r = subprocess.run([sys.executable, BUILD, str(MINI), "--out", str(out)],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    assert out.exists() and "built: 4 questions" in r.stdout


def test_pictures_embedded(tmp_path):
    out, _ = build()
    pictures = script(out, "images")
    assert list(pictures) == ["A_picture"] and pictures["A_picture"].startswith("data:image/jpeg;base64,")
    q = copy_quiz(MINI, tmp_path / "q")
    (q / "images" / "A_picture.jpg").unlink()
    quiz = load_quiz(q)
    with pytest.raises(Exception, match="A_picture"):
        build_html(quiz.cfg, quiz.bank, quiz.folder)


class _Text(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_script = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.in_script += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.in_script -= 1

    def handle_data(self, data):
        if not self.in_script:
            self.parts.append(data)


def test_cyrillic_page_text_has_no_latin():
    out, _ = build(MINI_CYR)
    p = _Text()
    p.feed(out)
    lat = re.findall(r"[A-Za-zČčĆćŠšĐđŽž]{3,}", " ".join(p.parts))
    assert lat == [], lat


def test_all_languages_inlined():
    out, _ = build()
    langs = script(out, "langs")
    assert {"en", "sr-Latn", "sr-Cyrl", "ru"} <= set(langs)
    assert langs["ru"]["strings"]["start"] and langs["en"]["letters"].startswith("abc")


def test_root_lang_is_content_language():
    out, _ = build(MINI_CYR)
    assert '<div lang="sr-Cyrl">' in out
    cfg = json.loads(re.search(r"const CFG = (.*?);\n", out).group(1))
    assert cfg["language"] == "ru" and cfg["contentLanguage"] == "sr-Cyrl"


def test_off_source_label_override():
    quiz = load_quiz(MINI)
    quiz.cfg["off_source_label"] = "van ovih strana"
    out = build_html(quiz.cfg, quiz.bank, quiz.folder)
    assert json.loads(re.search(r"const CFG = (.*?);\n", out).group(1))["offSourceLabel"] == "van ovih strana"


# Old Serbian names that must not come back (tests/legacy.py, which reads the author's old quizzes, is exempt).
OLD = re.compile(r"\b(banka|ucitaj|provera|izgradi|pregled|citaj|sablon|termini|kljuc|oblasti?|naslov|podnaslov|"
                 r"uvod|izlaz|izvor|pismo|prolaz|sastav|simulacija|slike|GREŠKA|ČITAJ|_tekst|kviz)\w*", re.I)
FILE_LIKE = re.compile(r"^--?\w[\w-]*$|\.(py|toml|json|html|jpg)$")


def _names_py(src: str):
    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if tok.type in (tokenize.NAME, tokenize.COMMENT):
            yield tok.start[0], tok.string
        elif tok.type == tokenize.STRING:
            body = re.sub(r"^[rbfuRBFU]*('''|\"\"\"|'|\")|('''|\"\"\"|'|\")$", "", tok.string)
            if FILE_LIKE.search(body):
                yield tok.start[0], body


def _names_toml(src: str):
    for n, line in enumerate(src.splitlines(), 1):
        m = re.match(r"\s*\[([^\]]+)\]|\s*([\w.-]+)\s*=", line)
        if m:
            yield n, m.group(1) or m.group(2)


def _names_html(src: str):
    for n, line in enumerate(src.splitlines(), 1):
        yield n, re.sub(r"'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"|`(?:[^`\\]|\\.)*`", "", line)
        for m in re.finditer(r'\b(?:id|class|data-[\w-]+)="([^"]*)"', line):
            yield n, m.group(1)


# Serbian words that docs may show as examples: the skill's trigger words, and Serbian citation formats.
ALLOWED_IN_DOCS = ('"kviz"',)


def _names_md(src: str):
    for n, line in enumerate(src.splitlines(), 1):
        for phrase in ALLOWED_IN_DOCS:
            line = line.replace(phrase, "")
        yield n, line


def test_no_old_names_in_repo():
    hits = []
    for p in sorted(SKILL.rglob("*")):
        if not p.is_file() or ".git" in p.parts or ".superpowers" in p.parts or "__pycache__" in p.parts:
            continue
        if p.name == "legacy.py":
            continue
        src = p.read_text(encoding="utf-8", errors="replace")
        names = {".py": _names_py, ".toml": _names_toml, ".html": _names_html, ".md": _names_md,
                 ".example": _names_md}.get(p.suffix)
        if names is None:
            continue
        for n, name in names(src):
            if p.name == "test_build.py" and "OLD = re.compile" in src.splitlines()[n - 1]:
                continue
            for m in OLD.finditer(name):
                hits.append(f"{p.relative_to(SKILL)}:{n}: {m.group(0)}")
    assert hits == []


def _search_meta(out):
    m = re.search(r'<meta name="claude:search" content="([^"]*)">', out)
    assert m, "no claude:search meta"
    return html.unescape(m.group(1))


def test_search_meta_made_from_the_quiz():
    out, quiz = build()
    text = _search_meta(out)
    assert re.match(r'<title>[^<]*</title>\n<meta name="claude:search" ', out)  # right after the title
    assert text.startswith("Mini, Probni kviz: a phone practice quiz with 4 multiple-choice questions")
    assert quiz.cfg["intro"] in text and "exam simulation of 3 questions with a pass mark" in text
    assert len(text) <= 600


def test_search_meta_from_description_escaped():
    quiz = load_quiz(MINI)
    quiz.cfg["description"] = 'A quiz with "quotes" & <tags>\n  over two lines.'
    out = build_html(quiz.cfg, quiz.bank, quiz.folder)
    assert _search_meta(out) == 'A quiz with "quotes" & <tags> over two lines.'
    assert "<tags>" not in out.split("</title>")[1].split(">", 1)[0]


def test_search_meta_long_intro_is_cut():
    quiz = load_quiz(MINI)
    quiz.cfg["intro"] = "Reč " * 400
    quiz.cfg["simulation"] = {"count": 3}  # no pass mark: a knowledge check
    text = _search_meta(build_html(quiz.cfg, quiz.bank, quiz.folder))
    assert len(text) <= 600 and "…" in text and text.endswith("a knowledge check of 3 questions with a score.")
