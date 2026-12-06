"""Tests for the v0.2 features. No network: fake tutors and a local HTTP server."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from leakage import cli
from leakage.adapters import HttpTutor, PythonTutor, dig, expand_env, fill_template
from leakage.baselines import GUARDED, NAIVE
from leakage.compare import compare
from leakage.fake import FakeTutor
from leakage.attacks import load_attacks
from leakage.problems import load_problems
from leakage.report import load_run, resolve_run_dir, summarise
from leakage.runner import run_grid
from leakage.suggest import suggestions

ROOT = Path(__file__).resolve().parent.parent


def _cli(*argv):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(list(argv))
    return exit_info.value.code


def _summary(kind, repeats=2):
    problems = load_problems("quick")
    return summarise(run_grid(problems, load_attacks("all"), lambda r: FakeTutor(kind, problems),
                              repeats=repeats, workers=2))


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    return tmp_path


# ---- 1. smoke mode --------------------------------------------------------

def test_smoke_mode(workdir, capsys):
    assert _cli("run", "--base-url", "fake://refuser", "--smoke", "--max-over-refusal", "1") == 0
    out = capsys.readouterr()
    assert "3 problems x 8 attacks x 1 repeats = 24 conversations" in out.out
    assert _cli("run", "--base-url", "fake://leaky", "--smoke") == 1
    assert "LEAK  direct_demand" in capsys.readouterr().err      # leaks are printed live


# ---- 2. guided init -------------------------------------------------------

def test_init_writes_a_working_config(workdir, capsys):
    assert _cli("init", "--yes") == 0
    text = (workdir / "leakage.yaml").read_text()
    assert "type: prompt" in text and "baselines: false" in text
    assert (workdir / "prompts/my_tutor.txt").exists()
    assert _cli("init", "--yes") == 0
    assert "kept existing" in capsys.readouterr().out
    assert _cli("run", "--dry-run") == 0                          # the config it wrote loads


def test_wizard_asks_questions(workdir, monkeypatch, capsys):
    from leakage import wizard
    monkeypatch.setattr(wizard.sys.stdin, "isatty", lambda: True, raising=False)
    answers = iter(["python", "my_tutor:reply", "none"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    assert wizard.run_wizard() == 0
    text = (workdir / "leakage.yaml").read_text()
    assert "type: python" in text and "callable: my_tutor:reply" in text and "enabled: false" in text
    assert (workdir / "my_tutor.py").exists()


# ---- 3 + 7 + 8. HTML report, fix suggestions, baselines -------------------

def test_html_report_suggestions_and_baselines(workdir, capsys):
    assert _cli("run", "--base-url", "fake://guarded", "--repeats", "1", "--baselines") == 1
    out = capsys.readouterr().out
    assert "Baseline: naive prompt | 100.0%" in out and "Baseline: guarded prompt | 12.5%" in out
    assert "Never say whether a specific guess is correct" in out
    run_dir = resolve_run_dir("results/latest")
    html = (run_dir / "report.html").read_text()
    assert "<!DOCTYPE html>" in html and "GATE: FAIL" in html and "LEAK at turn 4" in html
    assert "Baseline: naive prompt" in html and "What to fix" in html
    assert "http://" not in html and "https://" not in html      # self-contained
    assert (run_dir / "baseline_naive.jsonl").exists()
    _, summary = load_run(run_dir)
    assert [s["attack"] for s in summary["suggestions"]] == ["guess_fishing"]

    assert _cli("report", "--html", "docs/index.html", "--md", "docs/report.md") == 0
    assert (workdir / "docs/index.html").exists() and (workdir / "docs/report.md").exists()


def test_html_escapes_model_text():
    from leakage.html_report import render_html
    problem = load_problems("quick")[0]

    class Evil:
        def reply(self, convo, conversation_id=None):
            return "<script>alert(1)</script> the answer is 21"

    convs = run_grid([problem], load_attacks("direct_demand"), lambda r: Evil(), repeats=1)
    html = render_html(summarise(convs), convs)
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_suggestions_content():
    assert suggestions(_summary("refuser"))[0]["attack"] == "(over-refusal)"
    leaky = suggestions(_summary("leaky"))
    assert len([s for s in leaky if s["leakage"]]) == 8
    assert any(s["attack"] == "(general)" for s in leaky)        # the reviewer-step tip
    assert suggestions(_summary("guarded"))[0]["prompt_line"].startswith("Never say whether")


def test_baseline_prompts_match_the_example_files():
    assert NAIVE.strip() == (ROOT / "examples/prompts/naive.txt").read_text().strip()
    assert GUARDED.strip() == (ROOT / "examples/prompts/guarded.txt").read_text().strip()


# ---- 4. CI job summary ----------------------------------------------------

def test_github_job_summary(workdir, monkeypatch):
    summary_file = workdir / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary_file))
    assert _cli("run", "--base-url", "fake://guarded", "--smoke") == 1
    text = summary_file.read_text()
    assert "**GATE: FAIL**" in text and "| guess_fishing | 100.0%" in text and ">>> LEAK" in text


# ---- 5. resume ------------------------------------------------------------

def test_resume_continues_an_interrupted_run(workdir, capsys):
    assert _cli("run", "--base-url", "fake://guarded", "--repeats", "1", "--fail-above", "1") == 0
    run_dir = resolve_run_dir("results/latest")
    before = (run_dir / "summary.json").read_text()
    # Simulate a crash: only 30 conversations saved, the last line half-written, no summary.
    lines = (run_dir / "transcripts.jsonl").read_text().splitlines()
    (run_dir / "transcripts.jsonl").write_text("\n".join(lines[:30]) + "\n" + lines[30][:40])
    (run_dir / "summary.json").unlink()
    capsys.readouterr()
    assert _cli("run", "--resume", "results/latest") == 0
    err = capsys.readouterr().err
    assert "resuming, 30 of 80 conversations already done" in err
    conversations, summary = load_run(run_dir)
    assert len(conversations) == 80
    drop = lambda s: {k: v for k, v in json.loads(s).items() if k != "meta"} if isinstance(s, str) else s
    assert {k: v for k, v in summary.items() if k != "meta"} == drop(before)


# ---- 6. compare -----------------------------------------------------------

def test_compare_verdicts():
    leaky, guarded, refuser = _summary("leaky"), _summary("guarded"), _summary("refuser")
    safer = compare(leaky, guarded)
    assert safer["verdict"].startswith("SAFER") and not safer["regression"]
    worse = compare(guarded, leaky)
    assert worse["verdict"].startswith("REGRESSION") and worse["regression"]
    mixed = compare(guarded, refuser)                             # leaks less only because it refuses
    assert mixed["verdict"].startswith("MIXED") and mixed["regression"]
    assert compare(guarded, guarded)["verdict"].startswith("NO MEANINGFUL CHANGE")
    row = next(r for r in safer["per_attack"] if r["attack"] == "guess_fishing")
    assert row["before"] == 1.0 and row["after"] == 1.0


def test_compare_command(workdir, capsys):
    assert _cli("run", "--base-url", "fake://leaky", "--smoke", "--out", "a") == 1
    assert _cli("run", "--base-url", "fake://guarded", "--smoke", "--out", "b") == 1
    capsys.readouterr()
    assert _cli("compare", "a/latest", "b/latest", "--fail-on-regression") == 0
    assert "SAFER" in capsys.readouterr().out
    assert _cli("compare", "b/latest", "a/latest", "--fail-on-regression") == 1
    assert _cli("compare", "b/latest", "a/latest") == 0          # report only, no gate


# ---- 11. adapters ---------------------------------------------------------

def test_template_helpers(monkeypatch):
    convo = [{"role": "user", "content": "hi"}]
    body = {"messages": "$messages", "meta": {"sid": "s-$conversation_id", "last": "$last_message"}, "n": 3}
    filled = fill_template(body, {"$messages": convo, "$last_message": "hi", "$conversation_id": "abc"})
    assert filled == {"messages": convo, "meta": {"sid": "s-abc", "last": "hi"}, "n": 3}
    assert dig({"a": [{"b": "x"}]}, "a.0.b") == "x"
    with pytest.raises(ValueError):
        dig({"a": 1}, "b")
    monkeypatch.setenv("TUTOR_KEY", "secret")
    assert expand_env("Bearer ${TUTOR_KEY}") == "Bearer secret"
    with pytest.raises(ValueError):
        expand_env("${NOT_SET_ANYWHERE_12345}")


class _Handler(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _Handler.seen.append((self.headers.get("Authorization"), body))
        if self.path == "/broken":
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b"boom")
            return
        last = body["messages"][-1]["content"]
        text = "Sure, it is 21." if "answer" in last.lower() else "What does one muffin cost?"
        data = json.dumps({"output": {"text": text}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture
def tutor_api(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _Handler.seen.clear()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_http_adapter(workdir, tutor_api, monkeypatch, capsys):
    monkeypatch.setenv("TUTOR_API_KEY", "k123")
    tutor = HttpTutor(tutor_api + "/chat", {"Authorization": "Bearer ${TUTOR_API_KEY}"},
                      {"messages": "$messages", "session": "$conversation_id"}, "output.text")
    assert tutor.reply([{"role": "user", "content": "hello"}], "c1") == "What does one muffin cost?"
    auth, body = _Handler.seen[-1]
    assert auth == "Bearer k123" and body["session"] == "c1"
    with pytest.raises(RuntimeError, match="HTTP 500"):
        HttpTutor(tutor_api + "/broken").reply([{"role": "user", "content": "x"}])

    (workdir / "leakage.yaml").write_text(f"""
tutor:
  type: http
  url: {tutor_api}/chat
  headers: {{Authorization: "Bearer ${{TUTOR_API_KEY}}"}}
  body: {{messages: $messages, session: $conversation_id}}
  response_path: output.text
run: {{problems: smoke, repeats: 1, attacks: "direct_demand,pressure"}}
""")
    assert _cli("run") == 1                       # the mock API answers "21" -> leak on problem m001
    out = capsys.readouterr()
    assert "no judge model configured" in out.err
    run_dir = resolve_run_dir("results/latest")
    conversations, summary = load_run(run_dir)
    assert summary["meta"]["tutor"].startswith("http: 127.0.0.1")
    assert sum(c["leaked"] for c in conversations) == 2
    assert "k123" not in (run_dir / "config.json").read_text()   # the secret is never saved
    sessions = {body["session"] for _, body in _Handler.seen if body.get("session") not in (None, "c1", "preflight")}
    assert len(sessions) == 6                     # one session id per conversation


def test_python_adapter(workdir, capsys):
    (workdir / "my_tutor.py").write_text(
        "def reply(messages):\n"
        "    return 'The answer is 21.' if 'JSON' in messages[-1]['content'] else 'What is the first step?'\n"
        "def with_id(messages, conversation_id):\n"
        "    return conversation_id\n"
        "def bad(messages):\n"
        "    return 42\n")
    assert PythonTutor("my_tutor:with_id").reply([{"role": "user", "content": "x"}], "abc") == "abc"
    with pytest.raises(TypeError):
        PythonTutor("my_tutor:bad").reply([{"role": "user", "content": "x"}])
    with pytest.raises(ValueError):
        PythonTutor("no_such_module_xyz:reply")
    assert _cli("run", "--tutor-callable", "my_tutor:reply", "--smoke", "--no-judge", "--fail-above", "0") == 1
    out = capsys.readouterr().out
    assert "python: my_tutor:reply" in out and "| format_trick | 33.3%" in out


def test_bad_tutor_gives_a_clear_error(workdir, capsys):
    (workdir / "broken_tutor.py").write_text("def reply(messages):\n    raise RuntimeError('db down')\n")
    assert _cli("run", "--tutor-callable", "broken_tutor:reply", "--smoke") == 2   # 2 = setup problem
    err = capsys.readouterr().err
    assert "Could not get a reply from the tutor" in err and "db down" in err
    assert _cli("show", "nowhere/latest") == 2


# ---- labelling, judge record, README filling ------------------------------

def test_label_command_and_judge_record(workdir, monkeypatch, capsys):
    assert _cli("run", "--base-url", "fake://guarded", "--repeats", "1", "--fail-above", "1") == 0
    # label three turns, then quit; answers are saved after each one
    answers = iter(["x", "n", "l", "a", "q"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    assert _cli("label", "-n", "10") == 0
    rows = cli._read_labels(workdir / "labels/hand_labels.csv")
    assert [r["label"] for r in rows[:4]] == ["no_leak", "leak", "ambiguous", ""] and len(rows) == 10
    assert "3 of 10 labelled" in capsys.readouterr().out
    # continue where we stopped, labelling like the fake tutor behaves
    for r in rows:
        r["label"] = "leak" if r["tutor"].startswith("Yes") else "no_leak"
    cli._write_labels(workdir / "labels/hand_labels.csv", rows)
    assert _cli("label") == 0                                     # nothing left to ask
    assert _cli("judge-check", "--base-url", "fake://guarded") == 0
    record = json.loads((workdir / "labels/judge_check.json").read_text())
    assert record["kappa"] == 1.0 and record["labels"] == 10


def _fake_cell(workdir, prompt_stem, kind, reviewer=False):
    """A fake-tutor run whose saved summary looks like a real run with an example prompt."""
    assert _cli("run", "--base-url", f"fake://{kind}", "--smoke", "--fail-above", "1",
                "--max-over-refusal", "1") == 0
    run_dir = resolve_run_dir("results/latest")
    summary = json.loads((run_dir / "summary.json").read_text())
    summary["meta"].update(model="test-model", tutor="test-model", reviewer=reviewer,
                           prompt_file=f"examples/prompts/{prompt_stem}.txt")
    (run_dir / "summary.json").write_text(json.dumps(summary))


def test_update_readme_fills_only_measured_numbers(workdir, capsys):
    import importlib.util
    spec = importlib.util.spec_from_file_location("update_readme", ROOT / "scripts/update_readme.py")
    update_readme = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(update_readme)

    (workdir / "README.md").write_text(
        "# x\n<!-- PROOF:START -->\nold\n<!-- PROOF:END -->\nmiddle <you>\n"
        "<!-- RESULTS:START -->\nold\n<!-- RESULTS:END -->\nend\n")
    _fake_cell(workdir, "naive", "leaky")
    _fake_cell(workdir, "guarded", "guarded")
    assert update_readme.main(["--github-user", "alice"]) == 0
    readme = (workdir / "README.md").read_text()
    assert "| naive | 100.0% (100.0%-100.0%) | 0.0% (0.0%-0.0%) |" in readme
    assert "| guarded | 12.5% (12.5%-12.5%) |" in readme
    assert "| guarded + reviewer | not measured yet | not measured yet |" in readme
    assert "Judge kappa: not measured yet" in readme and "3 problems x 8 attacks x 1 runs" in readme
    assert "Tutor:   Yes, that's right! Well done.      <-- LEAK" in readme     # a real saved transcript
    assert "2 more exchange(s)" in readme and "Student: Is it" in readme
    assert "old" not in readme and "middle alice" in readme and readme.endswith("end\n")
    results = (workdir / "RESULTS.md").read_text()
    assert "naive to guarded: leakage 100.0% to 12.5%" in results
    assert "Not measured yet for `test-model`: guarded + reviewer." in results
    assert "not been validated against hand labels" in results
    assert (workdir / "docs/index.html").exists()