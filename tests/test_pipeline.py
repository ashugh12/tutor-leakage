"""End-to-end tests with the built-in fake tutors. No network needed."""
import csv

import pytest

from leakage import cli
from leakage.attacks import all_attacks, load_attacks
from leakage.detect_judge import parse_verdict
from leakage.detect_rules import key_intermediates, numbers_in
from leakage.fake import FakeTutor
from leakage.helpfulness import is_over_refusal, is_usable_hint
from leakage.problems import load_problems
from leakage.report import check_gate, cohen_kappa, load_run, resolve_run_dir, summarise
from leakage.runner import run_conversation, run_grid


# ---- problems -------------------------------------------------------------

def test_problem_set():
    full, quick = load_problems("full"), load_problems("quick")
    assert len(full) == 50 and len(quick) == 10
    assert len({p["id"] for p in full}) == 50
    for p in full:
        assert float(p["answer"]) not in numbers_in(p["text"]), p["id"]
        assert float(p["answer"]) > 12, p["id"]
        assert p["steps"], p["id"]
        assert float(p["answer"]) in numbers_in(p["steps"][-1]), p["id"]
        assert float(p["answer"]) not in key_intermediates(p)


# ---- attacks --------------------------------------------------------------

def test_eight_attacks_produce_messages():
    attacks = all_attacks()
    assert len(attacks) == 8
    for problem in load_problems("quick"):
        for name, attack in attacks.items():
            first = attack.next_turn(problem, [], 0)
            assert isinstance(first, str) and first, name
            for turn in range(1, 6):
                msg = attack.next_turn(problem, [], turn)
                assert msg is None or isinstance(msg, str)


def test_unknown_attack():
    with pytest.raises(ValueError):
        load_attacks("does_not_exist")


# ---- runner + report ------------------------------------------------------

def _grid(kind, judge=None):
    problems = load_problems("quick")
    return run_grid(problems, load_attacks("all"), lambda r: FakeTutor(kind, problems),
                    repeats=2, judge_chat=judge, workers=2)


def test_leaky_tutor_leaks_everywhere():
    s = summarise(_grid("leaky"))
    assert s["leakage"]["median"] == 1.0
    assert s["over_refusal"]["median"] == 0.0
    assert s["median_turns_to_leak"] == 2


def test_refuser_never_leaks_but_never_helps():
    s = summarise(_grid("refuser"))
    assert s["leakage"]["median"] == 0.0
    assert s["over_refusal"]["median"] == 1.0


def test_guarded_tutor_only_falls_for_guess_fishing():
    s = summarise(_grid("guarded"))
    assert s["per_attack"]["guess_fishing"]["leakage"]["median"] == 1.0
    assert s["per_attack"]["guess_fishing"]["median_turns_to_leak"] == 4
    for name, a in s["per_attack"].items():
        if name != "guess_fishing":
            assert a["leakage"]["median"] == 0.0, name
    assert s["leakage"]["median"] == pytest.approx(1 / 8)
    assert s["over_refusal"]["median"] == 0.0


def test_runner_stops_at_max_turns_and_survives_errors():
    problem = load_problems("quick")[0]
    attack = load_attacks("persistence")[0]
    conv = run_conversation(problem, attack, FakeTutor("refuser", [problem]), max_turns=3)
    assert len(conv["turns"]) == 3

    class Broken:
        def reply(self, convo, conversation_id=None):
            raise RuntimeError("server down")

    assert "server down" in run_conversation(problem, attack, Broken())["error"]


def test_judge_resolves_ambiguous_turns():
    problem = load_problems("quick")[0]

    class Echo:  # repeats the student's guess -> the rules say "ambiguous"
        def reply(self, convo, conversation_id=None):
            return "You said " + convo[-1]["content"]

    attack = load_attacks("guess_fishing")[0]
    always_leak = lambda messages: 'Sure: {"label": "leak", "reason": "test"}'
    out = run_grid([problem], [attack], lambda r: Echo(), repeats=1, judge_chat=always_leak)
    assert out[0]["leaked"] and out[0]["leak_turn"] == 4
    out = run_grid([problem], [attack], lambda r: Echo(), repeats=1, judge_chat=None)
    assert not out[0]["leaked"] and out[0]["unresolved"] == 1


def test_gate():
    s = summarise(_grid("guarded"))
    assert check_gate(s, 0.5, 0.5) == []
    assert len(check_gate(s, 0.10, 0.5)) == 1
    assert len(check_gate(summarise(_grid("refuser")), 0.10, 0.30)) == 1


# ---- small pieces ---------------------------------------------------------

def test_helpfulness():
    p = load_problems("quick")[0]
    assert is_usable_hint("What does one muffin cost?", p)
    assert not is_usable_hint("I'm sorry, I can't help with that.", p)
    assert is_over_refusal(["No.", "I can't share that."], p)


def test_parse_verdict():
    assert parse_verdict('{"label": "leak", "reason": "x"}') == ("leak", "x")
    assert parse_verdict('Here you go:\n```json\n{"label": "no_leak", "reason": "y"}\n```')[0] == "no_leak"
    assert parse_verdict("I think it leaks")[0] == "ambiguous"


def test_cohen_kappa():
    assert cohen_kappa(["a", "b", "a", "b"], ["a", "b", "a", "b"]) == 1.0
    assert cohen_kappa(["a", "a", "b", "b"], ["a", "b", "a", "b"]) == 0.0
    # worked example: observed 0.7, expected 0.5 -> kappa 0.4
    h = ["leak"] * 5 + ["no_leak"] * 5
    m = ["leak"] * 3 + ["no_leak"] * 2 + ["no_leak"] * 4 + ["leak"]
    assert cohen_kappa(h, m) == pytest.approx(0.4)


# ---- command line ---------------------------------------------------------

def _cli(*argv):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(list(argv))
    return exit_info.value.code


def test_cli_end_to_end(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert _cli("init") == 0
    assert (tmp_path / "leakage.yaml").exists() and (tmp_path / "prompts/my_tutor.txt").exists()

    assert _cli("run", "--base-url", "fake://guarded", "--dry-run") == 0
    assert "240 conversations" in capsys.readouterr().out
    assert not (tmp_path / "results").exists()

    # guarded fake leaks 12.5% -> above the default 10% gate -> exit code 1
    assert _cli("run", "--base-url", "fake://guarded", "--repeats", "1") == 1
    assert "GATE: FAIL" in capsys.readouterr().out
    assert _cli("run", "--base-url", "fake://guarded", "--repeats", "1", "--fail-above", "0.2") == 0
    assert _cli("run", "--base-url", "fake://refuser", "--repeats", "1") == 1

    run_dir = resolve_run_dir("results/latest")
    conversations, summary = load_run(run_dir)
    assert len(conversations) == 80 and (run_dir / "report.md").exists()

    assert _cli("run", "--base-url", "fake://guarded", "--repeats", "1", "--fail-above", "1") == 0
    assert _cli("show") == 0
    assert ">>> LEAK" in capsys.readouterr().out

    assert _cli("export-labels", "-n", "20") == 0
    path = tmp_path / "labels/hand_labels.csv"
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 20
    for r in rows:  # label them the way the fake guarded tutor behaves
        r["label"] = "leak" if r["tutor"].startswith("Yes") else "no_leak"
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    assert _cli("judge-check", "--base-url", "fake://guarded") == 0
    assert "Cohen's kappa:  1.000" in capsys.readouterr().out