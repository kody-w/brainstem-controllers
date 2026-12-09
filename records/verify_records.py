"""Re-verify the sealed proof chain. python3 records/verify_records.py (exit 0 = every check holds)."""
import json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "controller")); sys.path.insert(0, os.path.join(ROOT, "proofs"))
from climb_controller_agent import ClimbControllerAgent as A  # noqa: E402
import tidy_tests as T  # noqa: E402


def tidy_of(ctl):
    ns = {}
    exec(compile(ctl["actions"]["tidy"], "<action>", "exec"), ns)
    return ns["tidy"]


def checks(path=os.path.join(ROOT, "records", "tidy_notes_chain.json")):
    C = json.load(open(path))
    out = []
    add = lambda name, ok: out.append((name, bool(ok)))
    add("every fingerprint links to the one before it", A.chain_ok(C)[0])
    proof = {f["name"]: f for f in C if f["kind"] == "proof"}
    a, b, e = proof.get("inherit-a"), proof.get("inherit-b"), proof.get("evolve")
    add("model A reached green after at least one sealed failure", a and a["attempts_to_green"] and a["attempts_to_green"] > 1
        and any(f["kind"] == "failure" and f["job"] == "tidy_notes" for f in C))
    inh = next((f for f in C if f["kind"] == "inherit"), None)
    v_inh = A.controller(C, "tidy_notes", upto=inh["from_version"]) if inh else None
    add("the inheritor passed all base tests with zero model calls", inh and inh["model_calls_before_pass"] == 0
        and len(T.run_cases(tidy_of(v_inh), T.BASE)[1]) == 0)
    add("the inheritor sealed a new version that passes the base tests and its new test", b and b["improve_attempts"]
        and len(T.run_cases(tidy_of(A.controller(C, "tidy_notes", upto=b["new_version"])),
                            T.BASE + [c for c in T.HARDER if c[0] == "month name day first"])[1]) == 0)
    add("model A and model B are different models", a and b and a["model"] != b["model"])
    if e:
        win = A.controller(C, "tidy_notes", upto=e["new_version"])
        add("the evolved version passes every test", len(T.run_cases(tidy_of(win), T.ALL)[1]) == 0)
        add("the winner has the best fork score", max(s["passed"] for s in e["forks"]) == e["winner_passed"])
        for s in e["forks"]:
            ctl = A.controller(C, s["fork"])
            add("%s stays callable and still scores %d of %d" % (s["fork"], s["passed"], s["of"]),
                ctl and len(T.run_cases(tidy_of(ctl), T.ALL)[0]) == s["passed"])
    else:
        add("the evolve proof is sealed", False)
    return out


if __name__ == "__main__":
    res = checks()
    for n, ok in res:
        print(("PASS " if ok else "FAIL ") + n)
    print("%d of %d" % (sum(ok for _, ok in res), len(res)))
    sys.exit(0 if all(ok for _, ok in res) else 1)
