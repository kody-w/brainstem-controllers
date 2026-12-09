// The Brainstem Controller Pattern: the proof's whole engine. Plain JavaScript, no dependencies, no network.
// One chain of frames holds everything. A controller is a frame. Its results are frames. Nothing else is stored.
// History, replay and resume are not features below: they are read straight off the chain.
const CF = (() => {
  const hex = b => [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, "0")).join("");
  const sha = async s => hex(await globalThis.crypto.subtle.digest("SHA-256", new TextEncoder().encode(s)));
  const canon = v => Array.isArray(v) ? "[" + v.map(canon).join(",") + "]"
    : v && typeof v === "object" ? "{" + Object.keys(v).sort().map(k => JSON.stringify(k) + ":" + canon(v[k])).join(",") + "}" : JSON.stringify(v);
  const ZERO = "0".repeat(64);
  const chain = () => ({ frames: [] });

  async function append(C, body) {
    const prev = C.frames.length ? C.frames.at(-1).hash : ZERO;
    const f = { n: C.frames.length + 1, ...body, prev };
    f.hash = await sha(canon(f));
    C.frames.push(f);
    return f;
  }
  async function chainOk(C) {
    let prev = ZERO;
    for (const f of C.frames) { const { hash, ...rest } = f; if (f.prev !== prev || hash !== await sha(canon(rest))) return { ok: false, at: f.n }; prev = hash; }
    return { ok: true, frames: C.frames.length };
  }
  // The controller, as of any frame number. Replay is just reading the chain up to that point.
  function controllerAt(C, name, upto = Infinity) {
    let cur = null;
    for (const f of C.frames) if (f.n <= upto && f.kind === "controller" && f.name === name) cur = f;
    return cur;
  }
  const history = (C, name) => C.frames.filter(f => f.kind === "controller" && f.name === name).map(f => ({ n: f.n, version: f.version, hash: f.hash, why: f.why }));

  // A new version of the controller frame. Creating, locking a hand step, healing and upgrading are all this.
  async function mutate(C, name, change, why) {
    const old = controllerAt(C, name);
    const actions = { ...(old ? old.actions : {}) }, hand = { ...(old ? old.hand : {}) };
    for (const [k, v] of Object.entries(change.actions || {})) { if (v === null) delete actions[k]; else { actions[k] = v; delete hand[k]; } }
    for (const [k, v] of Object.entries(change.hand || {})) hand[k] = v;
    if (old && canon(actions) === canon(old.actions) && canon(hand) === canon(old.hand)) return { added: false, frame: old };
    const frame = await append(C, { kind: "controller", name, version: old ? old.version + 1 : 1, actions, hand, why });
    return { added: true, frame };
  }
  const create = (C, name, actions = {}) => mutate(C, name, { actions }, "created");
  const byHand = (C, name, step, what) => mutate(C, name, { hand: { [step]: what } }, "tried by hand: " + step);
  const lock = (C, name, step, what) => mutate(C, name, { actions: { [step]: what } }, "locked: " + step);

  // The last sealed result for each action of a controller.
  function sealed(C, name) {
    const out = {};
    for (const f of C.frames) if (f.name === name && (f.kind === "result" || f.kind === "reopen")) out[f.action] = f;
    return out;
  }
  // run: one call. Each action whose sealed result was made by the same action text is skipped; the rest run and are sealed.
  async function run(C, name) {
    const ctl = controllerAt(C, name), done = sealed(C, name), ran = [], skipped = [];
    for (const a of Object.keys(ctl.actions).sort()) {
      const key = await sha(ctl.actions[a]);
      if (done[a] && done[a].kind === "result" && done[a].key === key) { skipped.push(a); continue; }
      await append(C, { kind: "result", name, action: a, key, by: ctl.hash });
      ran.push(a);
    }
    const stillByHand = Object.keys(ctl.hand).sort();
    return { ran, skipped, stillByHand, done: stillByHand.length === 0 };
  }
  // verify: is each sealed result still the result of the action as it stands now?
  async function verify(C, name) {
    const ctl = controllerAt(C, name), done = sealed(C, name), changed = [];
    const closed = Object.keys(done).filter(a => done[a].kind === "result").sort();
    for (const a of closed) if (!(a in ctl.actions) || await sha(ctl.actions[a]) !== done[a].key) changed.push(a);
    return { ok: !changed.length, total: closed.length, same: closed.length - changed.length, changed };
  }
  async function reopen(C, name, action, reason) {
    if (!reason || !String(reason).trim()) return { ok: false, said: "Reopening needs a reason." };
    await append(C, { kind: "reopen", name, action, reason: String(reason) });
    return { ok: true };
  }
  // A routine is a list of action names kept in the chain. It stops at the first failure and resumes there.
  async function routine(C, name, steps, act) {
    const last = [...C.frames].reverse().find(f => f.kind === "routine" && f.name === name);
    let at = last && canon(last.steps) === canon(steps) && !last.finished ? last.at : 0;
    const ran = [];
    for (let i = at; i < steps.length; i++) {
      let ok = false, why = "no action for this step";
      if (act[steps[i]]) { try { const r = await act[steps[i]](C); ok = r === true || (r && r.ok === true); why = ok ? "" : (r && r.why) || "the step said no"; } catch (e) { why = String(e.message || e); } }
      ran.push(steps[i]);
      if (!ok) { await append(C, { kind: "routine", name, steps, at: i, finished: false, why }); return { done: false, stoppedAt: steps[i], ran, why }; }
    }
    await append(C, { kind: "routine", name, steps, at: steps.length, finished: true });
    return { done: true, ran };
  }
  // A static template is a frozen copy of the actions. The world is what each action must do now.
  const snapshot = (C, name) => ({ ...controllerAt(C, name).actions });
  function meets(actions, world) {
    const failing = Object.keys(world).filter(a => actions[a] !== world[a]).sort();
    return { ok: !failing.length, failing };
  }
  // heal: the failure is sealed as a frame, and the failure itself drives the next version of the controller.
  async function heal(C, name, world) {
    const m = meets(controllerAt(C, name).actions, world);
    if (m.ok) return { healed: [], frame: null };
    await append(C, { kind: "failure", name, failing: m.failing });
    const change = Object.fromEntries(m.failing.map(a => [a, world[a]]));
    const r = await mutate(C, name, { actions: change }, "healed: " + m.failing.join(", "));
    return { healed: m.failing, frame: r.frame };
  }
  // retro: add a new check today and replay the whole history. Each past result is judged by the version that made it.
  function retro(C, name, check) {
    const byHash = Object.fromEntries(C.frames.filter(f => f.kind === "controller").map(f => [f.hash, f]));
    return C.frames.filter(f => f.kind === "result" && f.name === name).map(f => {
      const v = byHash[f.by];
      return { n: f.n, action: f.action, version: v.version, ok: !!check(f.action, v.actions[f.action]) };
    });
  }
  return { retro, snapshot, meets, heal, sha, chain, chainOk, controllerAt, history, mutate, create, byHand, lock, run, verify, reopen, routine };
})();
if (typeof module !== "undefined") module.exports = CF;
