"""A Brainstem controller whose memory is one chain of frames.

Drop this file into any Brainstem's agents/ folder and ask for it by chat.
Standard library only. It demonstrates the Brainstem controller pattern on itself:
a controller is a frame, every version of it is a frame, every result it seals is a frame,
and all of them sit in one append-only chain. History, replay and resume are read off the chain.

Actions
  by_hand   record a step tried by hand (the job is not done while any step stays by hand)
  lock      turn a step into an action: a new version of the controller frame
  run       one call: run each action, seal each result, skip results sealed by the same action text
  verify    which sealed results no longer match the action as it stands now
  history   every version of the controller, read off the chain
  replay    the controller as it was at a given version
  reopen    put an action back in the next run; needs a reason
  routine   an ordered list of steps kept as data; fail closed; resume at the failed step
  status    plain summary, including whether the chain is unbroken
"""
import hashlib
import json
import os
import subprocess

try:
    from agents.basic_agent import BasicAgent
except Exception:  # a tiny stand-in so the file also runs on its own
    class BasicAgent:
        def __init__(self, name, metadata):
            self.name, self.metadata = name, metadata

ZERO = "0" * 64


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canon(d):
    return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class ClimbControllerAgent(BasicAgent):
    def __init__(self, chain_path=None):
        self.name = "ClimbController"
        self.metadata = {
            "name": self.name,
            "description": "Locks in any job as a runnable frame: records steps tried by hand, locks them as actions "
                           "(each lock a new fingerprinted version), runs the job in one call, skips what is already "
                           "sealed, says what must be proved again, replays any past version, and runs routines that "
                           "stop at the failed step and resume there.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["by_hand", "lock", "run", "verify", "history", "replay",
                                                          "reopen", "routine", "status"]},
                    "job": {"type": "string", "description": "Which controller frame (one per job)."},
                    "step": {"type": "string", "description": "Name of the step or action."},
                    "what": {"type": "string", "description": "What the step does, in plain words or as a command."},
                    "version": {"type": "integer", "description": "For replay: which version."},
                    "reason": {"type": "string", "description": "For reopen: why."},
                    "name": {"type": "string", "description": "For routine: its name."},
                    "steps": {"type": "array", "items": {"type": "string"}, "description": "For routine: step names in order."},
                    "commands": {"type": "object", "description": "For routine: step name to an argv list, run without a shell; exit 0 passes."},
                },
                "required": ["action"],
            },
        }
        super().__init__(name=self.name, metadata=self.metadata)
        self.path = chain_path or os.environ.get("CONTROLLER_CHAIN") or os.path.expanduser("~/.brainstem-controllers/chain.json")

    # ---- the chain ----
    def load(self):
        if os.path.exists(self.path):
            with open(self.path) as f:
                return json.load(f)
        return []

    def _save(self, C):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.path + ".tmp", "w") as f:
            json.dump(C, f, indent=1, ensure_ascii=False)
        os.replace(self.path + ".tmp", self.path)

    def _append(self, C, body):
        f = dict(body, n=len(C) + 1, prev=C[-1]["hash"] if C else ZERO)
        f["hash"] = sha(canon(f))
        C.append(f)
        return f

    @staticmethod
    def chain_ok(C):
        prev = ZERO
        for f in C:
            rest = {k: v for k, v in f.items() if k != "hash"}
            if f["prev"] != prev or f["hash"] != sha(canon(rest)):
                return False, f["n"]
            prev = f["hash"]
        return True, len(C)

    @staticmethod
    def controller(C, job, upto=None):
        cur = None
        for f in C:
            if f["kind"] == "controller" and f["job"] == job and (upto is None or f["version"] <= upto):
                cur = f
        return cur

    def _mutate(self, C, job, actions=None, hand=None, why=""):
        old = self.controller(C, job)
        a = dict(old["actions"]) if old else {}
        h = dict(old["hand"]) if old else {}
        for k, v in (actions or {}).items():
            a[k] = v
            h.pop(k, None)
        h.update(hand or {})
        if old and canon(a) == canon(old["actions"]) and canon(h) == canon(old["hand"]):
            return None
        return self._append(C, {"kind": "controller", "job": job, "version": old["version"] + 1 if old else 1,
                                "actions": a, "hand": h, "why": why})

    @staticmethod
    def _sealed(C, job):
        out = {}
        for f in C:
            if f.get("job") == job and f["kind"] in ("result", "reopen"):
                out[f["step"]] = f
        return out

    def _changed(self, C, job):
        ctl, done = self.controller(C, job), self._sealed(C, job)
        closed = sorted(k for k, v in done.items() if v["kind"] == "result")
        return closed, [k for k in closed if k not in ctl["actions"] or sha(ctl["actions"][k]) != done[k]["key"]]

    # ---- actions ----
    def perform(self, **kw):
        fn = getattr(self, "_a_" + str(kw.get("action", "status")), None)
        if not fn:
            return "I have no action %r. I can: by_hand, lock, run, verify, history, replay, reopen, routine, status." % kw.get("action")
        C = self.load()
        out = fn(C, kw, kw.get("job") or "default")
        self._save(C)
        return out

    def _a_by_hand(self, C, kw, job):
        f = self._mutate(C, job, hand={kw["step"]: kw.get("what", "")}, why="tried by hand: " + kw["step"])
        return "Recorded %s as tried by hand (version %d). The job is not done until it is locked." % (kw["step"], f["version"] if f else self.controller(C, job)["version"])

    def _a_lock(self, C, kw, job):
        f = self._mutate(C, job, actions={kw["step"]: kw.get("what", "")}, why="locked: " + kw["step"])
        if not f:
            return "%s is already locked exactly like that. No new version." % kw["step"]
        return "Locked %s. The controller is now version %d (%s)." % (kw["step"], f["version"], f["hash"][:12])

    def _a_run(self, C, kw, job):
        ctl = self.controller(C, job)
        if not ctl:
            return "There is no controller for %r yet. Lock a step first." % job
        done, ran, skipped = self._sealed(C, job), [], []
        for a in sorted(ctl["actions"]):
            key = sha(ctl["actions"][a])
            if a in done and done[a]["kind"] == "result" and done[a]["key"] == key:
                skipped.append(a)
                continue
            self._append(C, {"kind": "result", "job": job, "step": a, "key": key, "by": ctl["hash"]})
            ran.append(a)
        msg = "Ran %d, skipped %d already sealed by the same action." % (len(ran), len(skipped))
        return msg + (" Not done: still by hand: %s." % ", ".join(sorted(ctl["hand"])) if ctl["hand"] else " Done.")

    def _a_verify(self, C, kw, job):
        closed, changed = self._changed(C, job)
        if not changed:
            return "Verified %d of %d: every sealed result matches its action." % (len(closed), len(closed))
        return "%d of %d match. Prove again: %s." % (len(closed) - len(changed), len(closed), ", ".join(changed))

    def _a_history(self, C, kw, job):
        rows = ["v%d %s %s" % (f["version"], f["hash"][:12], f["why"]) for f in C if f["kind"] == "controller" and f["job"] == job]
        return "\n".join(rows) or "No versions yet."

    def _a_replay(self, C, kw, job):
        f = self.controller(C, job, upto=int(kw.get("version", 1)))
        if not f:
            return "No such version."
        return "Version %d: actions %s; by hand %s." % (f["version"], json.dumps(f["actions"], ensure_ascii=False), json.dumps(f["hand"], ensure_ascii=False))

    def _a_reopen(self, C, kw, job):
        reason = (kw.get("reason") or "").strip()
        if not reason:
            return "Reopening needs a reason. Nothing changed."
        self._append(C, {"kind": "reopen", "job": job, "step": kw["step"], "reason": reason})
        return "Reopened %s: %s" % (kw["step"], reason)

    def _a_routine(self, C, kw, job):
        name, steps, cmds = kw.get("name") or "routine", list(kw.get("steps") or []), kw.get("commands") or {}
        last = next((f for f in reversed(C) if f["kind"] == "routine" and f["job"] == job and f["name"] == name), None)
        at = last["at"] if last and last["steps"] == steps and not last["finished"] else 0
        ran = []
        for i in range(at, len(steps)):
            step, ok, why = steps[i], False, "no action for this step"
            try:
                if step in cmds:
                    p = subprocess.run(cmds[step], capture_output=True, text=True)
                    ok, why = p.returncode == 0, ((p.stderr or p.stdout).strip()[-200:] or "exit %d" % p.returncode)
                elif step == "verify":
                    _, changed = self._changed(C, job)
                    ok, why = not changed, "prove again: " + ", ".join(changed)
                elif step == "run":
                    ok = "Done." in self._a_run(C, kw, job)
                    why = "the job is not done"
            except Exception as e:
                ok, why = False, str(e)
            ran.append(step)
            if not ok:
                self._append(C, {"kind": "routine", "job": job, "name": name, "steps": steps, "at": i, "finished": False, "why": why})
                return "Stopped at %s: %s. Ran: %s. Next time it resumes at %s." % (step, why, ", ".join(ran), step)
        self._append(C, {"kind": "routine", "job": job, "name": name, "steps": steps, "at": len(steps), "finished": True})
        return "Routine %s done. Ran: %s." % (name, ", ".join(ran))

    def _a_status(self, C, kw, job):
        ctl, ok = self.controller(C, job), self.chain_ok(C)
        if not ctl:
            return "No controller for %r yet. Chain of %d frames." % (job, len(C))
        closed, changed = self._changed(C, job)
        return "Version %d: %d actions locked, %d still by hand, %d sealed, %d to prove again. Chain of %d frames %s." % (
            ctl["version"], len(ctl["actions"]), len(ctl["hand"]), len(closed), len(changed), len(C),
            "unbroken" if ok[0] else "broken at frame %d" % ok[1])
