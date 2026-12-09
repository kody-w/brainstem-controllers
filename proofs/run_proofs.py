"""Run the two proofs with real model calls and seal every step in one chain.

  python3 proofs/run_proofs.py inherit-a MODEL   model A learns the job from its tests
  python3 proofs/run_proofs.py inherit-b MODEL   model B, a fresh process with only the controller and its chain
  python3 proofs/run_proofs.py evolve M1 M2 M3   three forks mutate toward the harder tests; the tests pick

Each phase is a separate process. Nothing passes between phases except records/tidy_notes_chain.json.
Model calls go through the `claude` command line tool, with no tools and no chat history.
"""
import json, os, re, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "controller")); sys.path.insert(0, HERE)
from climb_controller_agent import ClimbControllerAgent, sha  # noqa: E402
import tidy_tests as T  # noqa: E402

CHAIN = os.path.join(ROOT, "records", "tidy_notes_chain.json")
JOB, STEP = "tidy_notes", "tidy"
MAX_TRIES = 6


def load_action(code):
    ns = {}
    exec(compile(code, "<action>", "exec"), ns)
    return ns["tidy"]


def ask(model, prompt):
    """One model call, no tools, no history. Returns (code, model id the service reports, seconds)."""
    t = time.time()
    p = subprocess.run(["nice", "-n", "10", "claude", "-p", "--model", model, "--output-format", "json",
                        "--tools", "", "--no-session-persistence", "--setting-sources", ""],
                       input=prompt, capture_output=True, text=True, timeout=600, cwd="/tmp")
    out = json.loads(p.stdout)
    text = out.get("result", "")
    ids = [k for k in (out.get("modelUsage") or {}) if model.split("-")[0] in k] or list(out.get("modelUsage") or {})
    m = re.findall(r"```(?:python)?\n(.*?)```", text, re.S)
    return (m[-1] if m else text), (ids[0] if ids else model), round(time.time() - t, 1)


def show_fail(bad):
    return "\n".join("Case %r\ninput: %r\nwanted: %r\ngot: %r" % b for b in bad[:6])


class Run:
    def __init__(self):
        self.agent = ClimbControllerAgent(CHAIN)
        self.C = self.agent.load()

    def seal(self, body):
        f = self.agent._append(self.C, body)
        self.agent._save(self.C)
        return f

    def lock(self, job, code, why):
        f = self.agent._mutate(self.C, job, actions={STEP: code}, why=why)
        self.agent._save(self.C)
        self.agent.perform(action="run", job=job)  # seal the result of the action as it stands
        self.C = self.agent.load()
        return f or self.agent.controller(self.C, job)

    def test(self, job, ctl, cases, set_name, extra):
        try:
            ok, bad = T.run_cases(load_action(ctl["actions"][STEP]), cases)
        except Exception as e:
            ok, bad = [], [(c[0], c[1], c[2], "ERROR loading: %s" % e) for c in cases]
        self.seal(dict({"kind": "test", "job": job, "version": ctl["version"], "action_hash": ctl["hash"],
                        "set": set_name, "passed": len(ok), "of": len(cases), "failed": [b[0] for b in bad]}, **extra))
        return ok, bad


def climb(R, job, model, base_prompt, cases, set_name, start_code=None):
    """Try, test, seal each failure and heal, until the cases pass. Returns attempts used."""
    code, bad = start_code, None
    for attempt in range(1, MAX_TRIES + 1):
        prompt = base_prompt
        if bad:
            prompt += ("\n\nYour last version:\n```python\n%s```\nIt failed these tests:\n%s\nFix it. "
                       "Reply with only one Python code block." % (code, show_fail(bad)))
        code, mid, secs = ask(model, prompt)
        ctl = R.lock(job, code, "%s attempt %d by %s" % (set_name, attempt, mid))
        ok, bad = R.test(job, ctl, cases, set_name, {"model": mid, "attempt": attempt, "seconds": secs})
        if not bad:
            return attempt, mid
        R.seal({"kind": "failure", "job": job, "version": ctl["version"], "model": mid, "attempt": attempt,
                "cases": [{"case": b[0], "wanted": b[2], "got": b[3][:300]} for b in bad]})
    return None, mid


def lessons(R, job):
    """Each case that failed once and passed later is a lesson, sealed as a frame."""
    seen, out = {}, []
    for f in R.C:
        if f["kind"] == "failure" and f["job"] == job:
            for c in f["cases"]:
                seen.setdefault(c["case"], (f["attempt"], c["got"][:120]))
    for case, (att, got) in seen.items():
        out.append(R.seal({"kind": "lesson", "job": job, "case": case,
                           "lesson": "Case %r failed at attempt %d (it gave %r); the current action handles it." % (case, att, got)}))
    return out


def main():
    phase, models = sys.argv[1], sys.argv[2:]
    R = Run()
    if phase == "inherit-a":
        assert not R.C, "inherit-a starts a new chain"
        R.agent.perform(action="by_hand", job=JOB, step=STEP, what=T.SPEC); R.C = R.agent.load()
        prompt = T.SPEC + "\nReply with only one Python code block. Standard library only."
        n, mid = climb(R, JOB, models[0], prompt, T.BASE, "base")
        L = lessons(R, JOB)
        R.seal({"kind": "proof", "job": JOB, "name": "inherit-a", "model": mid, "attempts_to_green": n,
                "lessons": len(L)})
        print("A:", mid, "attempts to green:", n, "lessons:", len(L))
    elif phase == "inherit-b":
        # A fresh process. It knows the controller file and its chain, nothing else.
        ctl = R.agent.controller(R.C, JOB)
        t = time.time()
        ok, bad = R.test(JOB, ctl, T.BASE, "base", {"model": "none (inherited action called)", "attempt": 0})
        R.seal({"kind": "inherit", "job": JOB, "from_version": ctl["version"], "model_calls_before_pass": 0,
                "passed": len(ok), "of": len(T.BASE), "seconds": round(time.time() - t, 3)})
        new = [c for c in T.HARDER if c[0] == "month name day first"]
        L = [f["lesson"] for f in R.C if f["kind"] == "lesson"]
        prompt = ("You inherit this working action from a controller chain. Its lessons:\n- " + "\n- ".join(L) +
                  "\n\nThe action:\n```python\n%s```\n\n%s\nOne new test must now also pass:\n%s\n"
                  "Improve the action. Keep every old behavior. Reply with only one Python code block."
                  % (ctl["actions"][STEP], T.SPEC, show_fail([(n, i, w, "(not run yet)") for n, i, w in new])))
        n, mid = climb(R, JOB, models[0], prompt, T.BASE + new, "base+1")
        v = R.agent.controller(R.C, JOB)
        R.seal({"kind": "proof", "job": JOB, "name": "inherit-b", "model": mid, "model_calls_before_pass": 0,
                "inherited_version": ctl["version"], "base_passed_on_inherit": len(ok), "base_of": len(T.BASE),
                "improve_attempts": n, "new_version": v["version"], "new_version_hash": v["hash"]})
        print("B:", mid, "passed", len(ok), "of", len(T.BASE), "with 0 model calls; improve attempts:", n, "-> v%d" % v["version"])
    elif phase == "evolve":
        parent = R.agent.controller(R.C, JOB)
        prompt = ("Improve this action.\n```python\n%s```\n\n%s\n%s\nThese new tests must pass, and every old behavior "
                  "must stay:\n%s\nReply with only one Python code block. Standard library only."
                  % (parent["actions"][STEP], T.SPEC, T.HARDER_SPEC,
                     show_fail([(n, i, w, "(not run yet)") for n, i, w in T.HARDER])))
        scores = []
        for k, model in enumerate(models):
            fork = "%s/fork-%d" % (JOB, k + 1)
            code, mid, secs = ask(model, prompt)
            ctl = R.lock(fork, code, "fork %d of %s v%d by %s" % (k + 1, JOB, parent["version"], mid))
            ok, _ = R.test(fork, ctl, T.ALL, "all", {"model": mid, "seconds": secs, "bytes": len(code.encode())})
            scores.append({"fork": fork, "model": mid, "passed": len(ok), "of": len(T.ALL), "seconds": secs,
                           "bytes": len(code.encode()), "version_hash": ctl["hash"]})
        best = sorted(scores, key=lambda s: (-s["passed"], s["bytes"], s["seconds"]))[0]
        win = R.agent.controller(R.C, best["fork"])
        v = R.lock(JOB, win["actions"][STEP], "evolved: %s won %d of %d (%s)" % (best["fork"], best["passed"], best["of"], best["model"]))
        ok, _ = R.test(JOB, v, T.ALL, "all", {"model": "winner re-run"})
        R.seal({"kind": "proof", "job": JOB, "name": "evolve", "parent_version": parent["version"], "forks": scores,
                "winner": best["fork"], "new_version": v["version"], "new_version_hash": v["hash"],
                "winner_passed": len(ok), "of": len(T.ALL)})
        print(json.dumps(scores, indent=1)); print("winner", best["fork"], "-> v%d" % v["version"], len(ok), "of", len(T.ALL))


if __name__ == "__main__":
    main()
