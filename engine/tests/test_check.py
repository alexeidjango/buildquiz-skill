import subprocess
import sys
import tomllib

import pytest

from conftest import ENGINE, MINI, MINI_CYR
from check import check, notes, summary
from load import load_quiz

CHECK = ENGINE / "check.py"


def mini():
    return load_quiz(MINI)


def question(k, text):
    return next(p for p in k.bank if p["q"].startswith(text))


def one(problems, part):
    assert len(problems) == 1, problems
    assert part in problems[0], problems


def test_fixture_passes():
    assert check(mini()) == []
    assert check(load_quiz(MINI_CYR)) == []


def test_two_options():
    k = mini()
    p = question(k, "Glavni grad")
    p["opts"] = p["opts"][:2]
    one(check(k), p["id"])


def test_duplicate_options():
    k = mini()
    p = question(k, "Glavni grad")
    p["opts"][2]["t"] = p["opts"][1]["t"].upper()
    one(check(k), p["id"])


def test_all_correct():
    k = mini()
    p = question(k, "Glavni grad")
    p["ok"] = [0, 1, 2]
    one(check(k), p["id"])


def test_empty_why():
    k = mini()
    p = question(k, "Glavni grad")
    p["opts"][1]["why"] = "  "
    one(check(k), p["id"])


def test_repeated_question():
    k = mini()
    p = question(k, "Glavni grad")
    p["q"] = question(k, "Koliko je x")["q"]
    one(check(k), p["id"])


def test_same_question_different_picture_ok():
    k = mini()
    question(k, "Koje su boje")["q"] = question(k, "Šta je prikazano")["q"]
    assert check(k) == []


def test_unknown_area():
    k = mini()
    p = question(k, "Koliko je x")  # not the question that covers topic B
    p["area"] = "Z"
    one(check(k), p["id"])


def test_why_without_source():
    k = mini()
    p = question(k, "Glavni grad")
    p["opts"][1]["why"] = "Novi Sad nije glavni grad."
    one(check(k), p["id"])


def test_off_source_why_without_citation_ok():
    k = mini()
    p = question(k, "Glavni grad")
    p["off_source"] = True
    p["opts"][1]["why"] = "Opšte znanje."
    assert check(k) == []


def test_uncovered_term_is_a_note_with_min_per_topic_0():
    k = mini(); k.cfg["min_per_topic"] = 0
    k.terms["nepostojeći"] = r"xyzzy"; k.term_area["nepostojeći"] = "A"
    assert check(k) == []
    assert notes(k) == ["terms: nepostojeći (A): not in any question"]
    assert notes(k, areas="B") == []
    k.term_area["nepostojeći"] = None
    assert notes(k) == ["terms: nepostojeći (-): not in any question"]


def test_topic_below_min_per_topic_fails():
    k = mini()  # the fixture sets min_per_topic = 1
    k.terms["nepostojeći"] = r"xyzzy"; k.term_area["nepostojeći"] = "A"
    one(check(k), "terms: nepostojeći (A): asked by 0 question(s), min_per_topic is 1")
    assert notes(k) == []  # a problem, not a note
    assert check(k, areas="B") == []  # out of scope


def test_default_min_per_topic_is_2():
    from load import MIN_PER_TOPIC, validate_config
    cfg = tomllib.loads((MINI / "quiz.toml").read_text(encoding="utf-8"))
    del cfg["min_per_topic"]
    assert validate_config(cfg)["min_per_topic"] == MIN_PER_TOPIC == 2
    k = mini(); k.cfg["min_per_topic"] = 2
    one(check(k), "terms: glavni grad (B): asked by 1 question(s) (B002), min_per_topic is 2")  # crven: 2 questions


def test_topic_counts_only_its_area_and_correct_options():
    k = mini(); k.cfg["min_per_topic"] = 1
    k.terms["novi sad"] = r"Novi Sad"; k.term_area["novi sad"] = "B"  # only in a wrong option
    k.terms["beograd u A"] = r"Beograd"; k.term_area["beograd u A"] = "A"  # only in an area-B question
    p = check(k)
    assert sorted(x.split(":")[1].strip().split(" (")[0] for x in p) == ["beograd u A", "novi sad"], p


def test_cli_coverage_exit_codes(mini_copy):
    (mini_copy / "terms.py").write_text('TERMS = {"A": {"xyzzy": r"xyzzy"}}\n', encoding="utf-8")
    r = subprocess.run([sys.executable, CHECK, str(mini_copy)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 1 and "ERROR terms: xyzzy (A)" in r.stdout, r.stdout
    toml = mini_copy / "quiz.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace("min_per_topic = 1", "min_per_topic = 0"),
                    encoding="utf-8")
    r = subprocess.run([sys.executable, CHECK, str(mini_copy)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0 and "NOTE terms: xyzzy (A)" in r.stdout, r.stdout


def test_long_correct_option_fails():
    k = mini()
    p = question(k, "Glavni grad")
    p["opts"][p["ok"][0]]["t"] = "Beograd, glavni grad i najveći grad Srbije"
    one(check(k), f"{p['id']}: the correct option is")
    k.cfg["max_answer_length_ratio"] = 0  # switched off
    assert check(k) == []


def test_long_correct_option_ok_when_close_or_short():
    k = mini()
    p = question(k, "Glavni grad")
    p["opts"][p["ok"][0]]["t"] = "Beograd na Dunavu"  # 17 vs "Novi Sad" 8: 2.1x and 9 longer
    one(check(k), p["id"])
    p["opts"][p["ok"][0]]["t"] = "Beograd grad"  # 12 vs 8: 1.5x but only 4 characters longer
    assert check(k) == []
    p["opts"][p["ok"][0]]["t"] = "Beograd"
    p["opts"][1]["t"] = "Novi Sad na Dunavu"  # a long wrong option never fails
    assert check(k) == []


def test_multi_answer_has_no_length_check():
    k = mini()
    p = question(k, "Koje su boje")
    p["opts"][p["ok"][0]]["t"] = "crvena, kao na mnogim zastavama Evrope i sveta"
    assert check(k) == []


def test_config_validation_new_fields():
    from load import QuizError, validate_config
    base = tomllib.loads((MINI / "quiz.toml").read_text(encoding="utf-8"))
    for field, bad in (("min_per_topic", -1), ("min_per_topic", True), ("min_per_topic", 1.5),
                       ("max_answer_length_ratio", 0.5), ("max_answer_length_ratio", "1.2"),
                       ("description", 7), ("description", "x" * 601)):
        cfg = dict(base); cfg[field] = bad
        with pytest.raises(QuizError, match=field):
            validate_config(cfg)


def test_bad_term_regex():
    k = mini()
    k.terms["loš"] = r"("
    k.term_area["loš"] = "A"
    one(check(k), "terms: loš: invalid regex")


def test_unused_key_number():
    k = mini()
    k.items["O2"] = "B"
    one(check(k), "items: O2")


def test_unknown_key_id():
    k = mini()
    p = question(k, "Glavni grad")
    p["items"] = ["O9"]
    one(check(k), "O9")


def test_missing_picture():
    k = mini()
    p = question(k, "Šta je prikazano")
    p["img"] = "A_nema"
    one(check(k), "A_nema")


def test_latin_in_cyr_quiz():
    k = load_quiz(MINI_CYR)
    p = question(k, "Главни град")
    p["opts"][0]["why"] = "стр. 5: Београд, 3 cm на мапи."
    one(check(k), p["id"])
    k.cfg["latin_allowed"] = ["cm"]
    assert check(k) == []


def test_area_ignores_broken_other_area(mini_copy):
    (mini_copy / "bank_b.py").write_text("from bank import Q\nQ(\n", encoding="utf-8")
    r = subprocess.run([sys.executable, CHECK, str(mini_copy), "--area", "A"],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
    r = subprocess.run([sys.executable, CHECK, str(mini_copy)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 1 and "bank_b.py" in r.stdout


def test_area_limits_coverage():
    k = load_quiz(MINI, areas="A")
    assert check(k, areas="A") == []


def test_sim_larger_than_bank():
    k = mini()
    k.cfg["simulation"]["count"] = 99
    one(check(k), "config:")
    k = mini()
    del k.cfg["simulation"]["count"]
    k.cfg["simulation"]["mix"] = {"A": 9}
    p = check(k)
    one(p, "config:")
    assert "A" in p[0]


def test_summary():
    s = summary(mini())
    assert "4" in s and "A: 2" in s and "B: 2" in s


def test_cli_exit_codes(mini_copy):
    r = subprocess.run([sys.executable, CHECK, str(MINI)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
    s = (mini_copy / "bank_b.py").read_text(encoding="utf-8")
    (mini_copy / "bank_b.py").write_text(s.replace("P1, sl. 5: Beograd.", "Beograd."), encoding="utf-8")
    r = subprocess.run([sys.executable, CHECK, str(mini_copy)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 1 and "ERROR" in r.stdout


def test_area_lowercase_checks_that_area(mini_copy):
    s = (mini_copy / "bank_b.py").read_text(encoding="utf-8")
    (mini_copy / "bank_b.py").write_text(s.replace("P1, sl. 5: Beograd.", "Beograd."), encoding="utf-8")
    for area, code_ in (("b", 1), ("B", 1), ("Z", 1), ("a", 0)):
        r = subprocess.run([sys.executable, CHECK, str(mini_copy), "--area", area],
                           capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == code_, (area, r.stdout)


def test_latin_in_cyr_config():
    k = load_quiz(MINI_CYR)
    k.cfg["intro"] = "Mali kviz za decu."
    k.cfg["areas"]["A"] = "Prva oblast"
    p = check(k)
    assert len(p) == 2 and all(x.startswith("config:") for x in p), p


def test_pass_mark_above_sim_size():
    k = mini()
    k.cfg["simulation"]["pass_mark"] = 9
    one(check(k), "pass_mark")


def test_empty_area():
    k = mini()
    k.cfg["areas"]["C"] = "Treća oblast"
    one(check(k), "C")


def test_cap_exceeded():
    k = mini(); k.cfg["cap"] = {"A": 1, "B": 2}
    one(check(k), "cap: area A has 2 questions, cap 1")


def test_no_cap_is_uncapped():
    k = mini(); assert k.cfg["cap"] is None and check(k) == []


def test_cap_area_scope():
    k = mini(); k.cfg["cap"] = {"A": 1, "B": 2}  # A (2 questions) is over its cap but out of scope
    assert check(k, areas="B") == []
