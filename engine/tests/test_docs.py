import re
import tomllib

from conftest import ENGINE, SKILL
from load import validate_config

SKILL_MD = (SKILL / "SKILL.md").read_text(encoding="utf-8")
README = (SKILL / "README.md").read_text(encoding="utf-8")
EXAMPLE = SKILL / "reference" / "quiz.toml.example"


def test_example_config_loads():
    text = EXAMPLE.read_text(encoding="utf-8")
    cfg = validate_config(tomllib.loads(text))
    assert cfg["language"] and cfg["content_language"]
    assert cfg["cap"] and "[cap]" in text
    for key in ("language", "content_language", "cyrillic_only", "latin_allowed", "off_source_label"):
        assert re.search(rf"^#? ?{key} =", text, re.M), key


def test_skill_md_commands_exist():
    for doc in (SKILL_MD, README):
        for name in re.findall(r"python E/(\w+)\.py", doc) + re.findall(r"engine/(\w+)\.py", doc):
            assert (ENGINE / f"{name}.py").exists(), name
        for name in re.findall(r"reference/([\w.-]+\w)", doc):
            assert (SKILL / "reference" / name).exists(), name


def test_checkpoint_asks_language():
    step3 = SKILL_MD[SKILL_MD.index("### 3."):SKILL_MD.index("### 4.")]
    assert "screen language" in step3 and "cyrillic_only" in step3
    for name in ("English", "Srpski", "Српски", "Русский"):
        assert name in step3, name


def test_readme_explains_adding_a_language():
    assert "## Adding a screen language" in README and "en.json" in README


def test_book_quizzes_set_off_source_label():
    steps = SKILL_MD[SKILL_MD.index("### 2."):SKILL_MD.index("### 4.")]
    assert "off_source_label" in steps and "book" in steps.lower()


def test_helpers_run_on_sonnet():
    assert SKILL_MD.count('model: "sonnet"') >= 3  # transcription, writers, reviewers
    for word in ("Transcribe", "Write", "Review"):
        assert f"`{word}" in SKILL_MD, word  # Agent descriptions usage.py groups by


def test_checkpoint_sets_cap():
    step3 = SKILL_MD[SKILL_MD.index("### 3."):SKILL_MD.index("### 4.")]
    assert "[cap]" in step3 and "4 ×" in step3 and "merged" in step3


def test_report_has_usage_and_left_out_topics():
    step10 = SKILL_MD[SKILL_MD.index("### 10."):SKILL_MD.index("## Rebuild")]
    assert "python E/usage.py" in step10 and "NOTE" in step10


def test_writers_fill_a_cap():
    writer = (SKILL / "reference" / "area-writer.md").read_text(encoding="utf-8")
    for doc in (SKILL_MD, writer):
        assert "cover every fact" not in doc.lower() and "every fact once" not in doc.lower()
    assert "Your cap:" in writer


def test_terms_for_text_layer_slides():
    step4 = SKILL_MD[SKILL_MD.index("### 4."):SKILL_MD.index("### 5.")]
    assert "slide headings" in step4 and "transcriptions" in step4


def test_coverage_and_length_rules_documented():
    step3 = SKILL_MD[SKILL_MD.index("### 3."):SKILL_MD.index("### 4.")]
    assert "min_per_topic" in step3 and "2 ×" in step3 and "description" in step3
    step6 = SKILL_MD[SKILL_MD.index("### 6."):SKILL_MD.index("### 7.")]
    assert "min_per_topic" in step6 and "length" in step6
    writer = (SKILL / "reference" / "area-writer.md").read_text(encoding="utf-8")
    assert "ALWAYS two lists" in writer and "the reverse direction" in writer and "1.15x" in writer
    rebuild = SKILL_MD[SKILL_MD.index("## Rebuild"):SKILL_MD.index("## Screen languages")]
    assert "min_per_topic = 0" in rebuild and "max_answer_length_ratio = 0" in rebuild
