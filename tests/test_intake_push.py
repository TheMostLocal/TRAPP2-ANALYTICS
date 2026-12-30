# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_intake_push.py
#  z406 - two jobs write data/intake now: the news run (its candidates and the answers) and, every half hour, today's trends
#  (Review's answers with their books). A git merge of two versions of one JSON file can leave a file that is neither. This takes
#  the commit step out of both workflows as it stands and runs it against scratch repositories: the news run's files always stay
#  whole, and everything else each job saves lands. Needs git and bash; no network.
# ============================================================
import json
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_NOSYSTEM": "1", "PATH": "/usr/local/bin:/usr/bin:/bin"}


def step(workflow, name):
    """The shell of one step, as GitHub runs it."""
    text = (ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
    m = re.search(r"\n      - name: " + re.escape(name) + r"\n(.*?)(?=\n      - |\Z)", text, re.S)
    run = m.group(1).split("        run: |\n", 1)[1]
    return "\n".join(line[10:] for line in run.split("\n")).replace("sleep $((k * 3))", ":")


def sh(cmd, cwd):
    r = subprocess.run(["bash", "-e", "-c", cmd], cwd=cwd, env={**ENV, "HOME": str(cwd)}, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


def decisions(**rows):
    return json.dumps({"_schema": "valuatio-ticker-decisions/v1", "decisions": rows}, indent=1) + "\n"


def write(d, files):
    for k, v in files.items():
        p = Path(d) / k
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(v)


def race(first, second):
    """Both jobs check out the same commit; `first` saves and pushes, then `second`. -> the files on main."""
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        sh("git init -q --bare -b main origin.git && git clone -q origin.git seed 2>/dev/null", td)
        write(td / "seed", {"data/intake/news_candidates.json": '{"items": {}}\n', "data/trends/latest.json": "1\n", "data/health.json": "1\n"})
        sh("git add -A && git commit -qm seed && git push -q origin HEAD:main", td / "seed")
        for who in ("a", "b"):
            sh(f"git clone -q origin.git {who}", td)
        out = []
        for who, (wf, name, files) in (("a", first), ("b", second)):
            write(td / who, files)
            out.append(sh(step(wf, name), td / who))
        assert all("pushed" in x for x in out), out
        sh("git clone -q origin.git end", td)
        return {str(p.relative_to(td / "end")): p.read_text() for p in (td / "end").rglob("*") if p.is_file() and ".git/" not in str(p)}


NEWS = ("news.yml", "Commit data/intake (z376)")
TRENDS = ("trends.yml", "Commit & push")
N = {"data/intake/news_candidates.json": '{"items": {"DKNG": 1}}\n', "data/intake/decisions.json": decisions(ADSK={"answer": "accepted", "recordedAt": "15:19"}, SKHY={"answer": "accepted", "recordedAt": "15:19"})}
T = {"data/intake/decisions.json": decisions(SKHY={"answer": "accepted", "recordedAt": "15:15", "book": "TRAPP2-6"}, ZZZ={"answer": "declined", "recordedAt": "15:15"}), "data/trends/latest.json": "2\n"}


def test_the_news_run_keeps_its_files_whole():
    for order in ((TRENDS + (T,), NEWS + (N,)), (NEWS + (N,), TRENDS + (T,))):
        end = race(*order)
        assert end["data/intake/decisions.json"] == N["data/intake/decisions.json"] and end["data/intake/news_candidates.json"] == N["data/intake/news_candidates.json"], end["data/intake/decisions.json"]
        assert end["data/trends/latest.json"] == "2\n"                                    # what only the other job writes lands


def test_with_no_race_both_land():
    end = race(TRENDS + (T,), ("news.yml", NEWS[1], {"data/intake/news_candidates.json": '{"items": {"DKNG": 1}}\n'}))
    assert json.loads(end["data/intake/decisions.json"])["decisions"].keys() == {"SKHY", "ZZZ"} and "DKNG" in end["data/intake/news_candidates.json"]
    end = race(("trends.yml", TRENDS[1], {"data/trends/latest.json": "3\n"}), NEWS + (N,))
    assert end["data/trends/latest.json"] == "3\n" and end["data/intake/decisions.json"] == N["data/intake/decisions.json"]


if __name__ == "__main__":
    tests = [(k, v) for k, v in list(globals().items()) if k.startswith("test_")]
    for k, f in tests:
        f()
        print("PASS", k)
    print(f"{len(tests)} passed, 0 failed")
