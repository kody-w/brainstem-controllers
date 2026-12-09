// Brainstem Controllers: the dependency-free check. node scripts/check.mjs
import { createRequire } from "node:module";
import { readFileSync, existsSync, readdirSync, statSync } from "node:fs";
import { join, dirname, resolve, relative } from "node:path";
import { fileURLToPath } from "node:url";
const CF = createRequire(import.meta.url)("../play/core.js");
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
let pass = 0, total = 0;
const check = (name, ok) => { total++; pass += !!ok; console.log((ok ? "PASS " : "FAIL ") + name); };

// --- the controller is a frame ---
const C = CF.chain(), N = "notes";
await CF.create(C, N, {});
await CF.byHand(C, N, "tidy", "sort the notes by date and drop blank lines");
const r0 = await CF.run(C, N);
check("a step tried by hand keeps the job from being done", !r0.done && r0.stillByHand.join() === "tidy");
await CF.lock(C, N, "tidy", "sort the notes by date and drop blank lines");
await CF.lock(C, N, "summary", "write a five-line summary of the tidy notes");
const r1 = await CF.run(C, N);
check("once the hand step is locked, the whole job is one call and each result is sealed", r1.done && r1.ran.join() === "summary,tidy");
const len = C.frames.length, r2 = await CF.run(C, N);
check("calling again skips everything and adds no frames", r2.ran.length === 0 && r2.skipped.length === 2 && C.frames.length === len);
const same = await CF.lock(C, N, "tidy", "sort the notes by date and drop blank lines");
check("locking the same thing again is not a new version", !same.added);
check("history comes for free: four versions of the controller, read off the chain", CF.history(C, N).map(h => h.version).join() === "1,2,3,4");
await CF.lock(C, N, "summary", "write a three-line summary of the tidy notes");
const v = await CF.verify(C, N);
check("mutating an action makes verify ask for re-proof of that one", !v.ok && v.changed.join() === "summary" && v.same === 1);
const r3 = await CF.run(C, N);
check("resume comes for free: the next call redoes only the mutated action", r3.ran.join() === "summary" && r3.skipped.join() === "tidy");
const v3 = CF.controllerAt(C, N, CF.history(C, N)[3].n);
check("replay comes for free: the controller as it was at version 4 is read back exactly", v3.actions.summary.startsWith("write a five-line"));
const o1 = await CF.reopen(C, N, "tidy", " ");
check("reopening without a reason is refused", !o1.ok);
await CF.reopen(C, N, "tidy", "a person found blank lines left");
check("reopening with a reason puts that action back in the next call", (await CF.run(C, N)).ran.join() === "tidy");
// a routine: steps as data, stop at the failure, resume there
let calls = [], vOk = false;
const act = { guard: async () => (calls.push("guard"), true), baseline: async () => (calls.push("baseline"), true),
  verify: async () => (calls.push("verify"), { ok: vOk, why: "a proving check changed" }), resume: async () => (calls.push("resume"), true) };
const steps = ["guard", "baseline", "verify", "resume"];
const t1 = await CF.routine(C, "close the night", steps, act);
check("a routine stops at the step that fails", !t1.done && t1.stoppedAt === "verify" && calls.join() === "guard,baseline,verify");
vOk = true; calls = [];
const t2 = await CF.routine(C, "close the night", steps, act);
check("and the next run resumes at that step, not from the top", t2.done && calls.join() === "verify,resume");
check("a step added to a routine with no action behind it fails closed", !(await CF.routine(C, "close the night", [...steps, "release"], act)).done);
check("every frame, controller versions and results alike, is in one unbroken chain", (await CF.chainOk(C)).ok);
const D = structuredClone(C); D.frames[1].actions = { tidy: "something else" };
check("changing an old version of the controller breaks the chain at that frame", (await CF.chainOk(D)).at === 2);
check("fingerprints are real SHA-256", (await CF.sha("abc")) === "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");

// over iterations: a static copy stays brittle, the controller heals itself toward the world
const L2 = CF.chain();
await CF.create(L2, "close", { release: "tag and push", verify: "verify 29 proofs" });
const frozen = CF.snapshot(L2, "close");
const world = { release: "tag, push and check the remote matches", verify: "verify 29 proofs" };
check("after a check changes, a static copy of the routine fails", !CF.meets(frozen, world).ok && CF.meets(frozen, world).failing.join() === "release");
const hl = await CF.heal(L2, "close", world);
check("the controller seals the failure and its next version passes", hl.healed.join() === "release" && CF.meets(CF.controllerAt(L2, "close").actions, world).ok && L2.frames.some(f => f.kind === "failure"));
check("the static copy still fails: nothing changes it", !CF.meets(frozen, world).ok);
check("the old version stays callable after the heal", CF.controllerAt(L2, "close", 1).actions.release === "tag and push" && (await CF.chainOk(L2)).ok);
check("healing when nothing fails adds no frame", (await CF.heal(L2, "close", world)).frame === null);

// retroactive truth: a check added today judges every past result
const L3 = CF.chain();
await CF.create(L3, "notes", { summary: "write a five-line summary" }); await CF.run(L3, "notes");
await CF.lock(L3, "notes", "summary", "write a three-line summary"); await CF.run(L3, "notes");
const len3 = L3.frames.length;
const past = CF.retro(L3, "notes", (a, text) => a !== "summary" || !/five-line/.test(text));
check("a new check replayed over history names the past result that would now fail", past.length === 2 && past.filter(x => !x.ok).map(x => x.version).join() === "1" && past.find(x => x.ok).version === 2);
check("replaying history with a new check adds nothing to the chain", L3.frames.length === len3);

// --- the repository ---
const files = []; (function walk(d) { for (const f of readdirSync(d)) { if (f === ".git" || f === "node_modules") continue; const p = join(d, f); statSync(p).isDirectory() ? walk(p) : files.push(p); } })(ROOT);
const SERIES = ["https://kody-w.github.io/frame-chains/paper.html", "https://kody-w.github.io/living-holograms/paper.html",
  "https://kody-w.github.io/thought-contracts/paper.html", "https://kody-w.github.io/shared-presents/paper.html",
  "https://kody-w.github.io/brainstem-controllers/paper.html", "https://kody-w.github.io/brainstem-controllers/play/replay.html",
  "https://github.com/kody-w/brainstem-controllers"];
const bad = [];
for (const f of files.filter(f => f.endsWith(".html"))) {
  const html = readFileSync(f, "utf8");
  for (const [, u] of html.matchAll(/(?:href|src)="([^"]+)"/g)) {
    if (u.startsWith("#")) { if (!html.includes(`id="${u.slice(1)}"`)) bad.push(relative(ROOT, f) + " " + u); continue; }
    if (/^https?:/.test(u)) { if (!SERIES.includes(u)) bad.push(relative(ROOT, f) + " " + u); continue; }
    const t = resolve(dirname(f), u.split("#")[0].split("?")[0]);
    if (!existsSync(t)) bad.push(relative(ROOT, f) + " " + u);
  }
}
check("every link resolves to a file in the repository or a page of the series" + (bad.length ? ": " + bad.join("; ") : ""), bad.length === 0);
// words that must never appear (kept encoded so this file does not carry them). Add more, one per line, in a local file named by FORBIDDEN_EXTRA.
const words = ["T3BlblJhcHB0ZXI=", "U3luYXBzZQ==", "YWlyYXB0cg=="].map(b => Buffer.from(b, "base64").toString());
if (process.env.FORBIDDEN_EXTRA && existsSync(process.env.FORBIDDEN_EXTRA)) words.push(...readFileSync(process.env.FORBIDDEN_EXTRA, "utf8").split("\n").map(s => s.trim()).filter(Boolean));
const hits = [];
for (const f of files) { const s = readFileSync(f, "utf8").toLowerCase(); for (const w of words) if (s.includes(w.toLowerCase())) hits.push(relative(ROOT, f)); }
check(`no forbidden words in any file (${words.length} words checked)` + (hits.length ? ": " + hits.join(", ") : ""), hits.length === 0);
const paper = readFileSync(join(ROOT, "paper.html"), "utf8");
const alien = paper.split('id="alien"')[1] || "";
const items = (alien.split("</ol>")[0].match(/<li[ >]/g) || []).length;
check(`the paper has a "More impressive, more alien" section with at least 7 items (${items})`, /More impressive, more alien/.test(paper) && items >= 7);
// plain-language check: prose sentences in the paper, the proof page and the README
function sentences(html) {
  const body = html.replace(/<script[\s\S]*?<\/script>/g, " ").replace(/<style[\s\S]*?<\/style>/g, " ").replace(/<head>[\s\S]*?<\/head>/, " ")
    .replace(/<ol class="refs">[\s\S]*?<\/ol>/g, " ").replace(/<(table|code|nav|footer)[\s\S]*?<\/\1>/g, " ");
  const text = body.replace(/<\/(p|li|h[1-6]|td|th|summary|div)>/g, ". ").replace(/<br>/g, ". ").replace(/<[^>]+>/g, " ")
    .replace(/&[a-z]+;/g, " ").replace(/```[\s\S]*?```/g, " ");
  return text.split(/(?<=[.!?])\s+|\n+/).map(t => t.trim().split(/\s+/).filter(w => /[A-Za-z0-9]/.test(w))).filter(w => w.length >= 3);
}
const prose = ["paper.html", "play/replay.html", "README.md"].flatMap(f => sentences(readFileSync(join(ROOT, f), "utf8")));
const longest = prose.reduce((a, s) => s.length > a.length ? s : a, []);
const avg = prose.reduce((a, s) => a + s.length, 0) / prose.length;
const over = prose.filter(s => s.length > 30);
console.log(`sentences: ${prose.length}, average ${avg.toFixed(1)} words, longest ${longest.length}`);
over.forEach(s => console.log("  LONG(" + s.length + ") " + s.join(" ")));
check("no prose sentence is over 30 words", over.length === 0);
console.log(`${pass} of ${total}`); process.exit(pass === total ? 0 : 1);
