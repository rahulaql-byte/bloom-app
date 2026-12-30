"""How close does a flower come to what you meant? Only you know, so you write the sentences.

You type a few sentences of your own. Each becomes a haiku and two flowers: "guided" (species and an emotion guide)
and "open" (the model shapes it alone). The page asks what you meant before it shows anything, then how close each came.
What the model assumed, and which flower was which, stay hidden until the end.

Your sentences go to Replicate, as they do on the live site. What you meant stays in your browser and is sent nowhere.
It touches no database, route or deployed file. Results go to bloom-backend/compare-out/, which git ignores.

Run from bloom-backend (needs REPLICATE_API_TOKEN in .env; it is never printed or saved):
    python tools/compare_models.py                 write 3 sentences; 9 calls with today's model
    python tools/compare_models.py                 again: fills in anything that failed, at no cost for the rest
    python tools/compare_models.py --new           write different sentences
    python tools/compare_models.py --repeat 5      one sentence, five flowers each way, all mixed together (11 calls):
                                                   does the AI see the same thing twice? Kept apart in compare-out/repeat
    python tools/compare_models.py --dry-run       made-up answers, no key, no cost
    python tools/compare_models.py --models all --prompts current,new      more models and both haiku prompts (many more calls)
"""

import argparse
import hashlib
import html
import json
import os
import random
import re
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

import replicate  # noqa: E402

import ai_pipeline  # noqa: E402
import flower_spec  # noqa: E402
from chance import chance_flower  # noqa: E402

LIVE = flower_spec._MODEL
# Names on Replicate change. Each is looked up before the run, and one that is not there is skipped with a note.
MODELS = [LIVE, "anthropic/claude-4.5-sonnet", "openai/gpt-5", "google/gemini-2.5-pro"]

PROMPTS = {"current": ai_pipeline._HAIKU_PROMPT, "new": (ROOT / "prompts" / "haiku_candidate.txt").read_text(encoding="utf-8")}

job = threading.local()  # which model the flower step should use on this thread
fields: dict[str, set] = {}


def ask(model: str, prompt: str, system: str = "", temperature: float = 0.7, short: bool = False) -> str:
    """Call one model. The live model gets exactly the settings the backend uses; others get only settings they accept."""
    if model == LIVE:
        given = {"prompt": prompt, "temperature": temperature, "top_p": 0.9, "max_tokens": 80 if short else 1500}
        if system:
            given["system_prompt"] = system
    else:
        ok = fields[model]
        given = {"prompt": prompt}
        if system:
            slot = next((k for k in ("system_prompt", "system_instruction") if k in ok), None)
            if slot:
                given[slot] = system
            else:
                given["prompt"] = f"{system}\n\n{prompt}"
        for k in ("max_tokens", "max_completion_tokens", "max_output_tokens"):  # room for models that think before answering
            if k in ok:
                given[k] = 6000
        if "temperature" in ok:
            given["temperature"] = temperature
    for attempt in range(4):
        try:
            out = replicate.run(model, input=given)
            text = (out if isinstance(out, str) else "".join(str(x) for x in out)).strip()
            if not text:
                raise RuntimeError("empty reply")
            return text
        except Exception as exc:  # rate limits pass; anything else is reported after the last try
            limited = "429" in str(exc) or "throttl" in str(exc).lower()
            if attempt == 3 or not (limited or str(exc) == "empty reply"):
                raise
            time.sleep(4 * (attempt + 1))
    raise RuntimeError("unreachable")


def pretend(model: str, prompt: str, system: str = "", temperature: float = 0.7, short: bool = False) -> str:
    rnd = random.Random(model + prompt + str(getattr(job, "turn", 0) or ""))
    if short:
        return "made-up line one\na made-up second line here\nmade-up line three"
    colour = lambda: "#%06x" % rnd.randrange(0x303030, 0xE0E0E0)  # noqa: E731
    if system == flower_spec._open_prompt():
        n = lambda: round(rnd.random(), 2)  # noqa: E731
        return json.dumps({"reading": "Made-up reading.", "why": "Made-up.", "flower": {
            "layers": [{"petals": rnd.randint(1, 20), **{k: n() for k in flower_spec._LAYER_FIELDS}} for _ in range(rnd.randint(1, 4))],
            "heart": {"size": n(), "threads": rnd.randint(0, 30)}, "leaves": {"count": rnd.randint(0, 3), "length": n(), "width": n()},
            "stem": {"height": n(), "lean": n() * 2 - 1}, "facing": n(), "irregularity": n(), "scale": n(), "colours": {k: colour() for k in flower_spec._COLOUR_ROLES}}})
    return json.dumps({
        "interpretation": {"summary": "Made-up reading.", "emotions": [{"name": "made-up", "weight": 1}], "valence": 0, "arousal": 0.4, "imagery": ["none"]},
        "flower": {"species": rnd.choice(flower_spec.SPECIES), "intensity": 0.6, "traits": {"openness": 0.6, "fragility": 0.4, "tension": 0.4},
                   "palette": {"primary": colour(), "secondary": colour(), "surreal": colour(), "stem": "#5f7a5a", "centre": colour()}},
        "rationale": "Made-up."})


def find(model: str) -> bool:
    if model == LIVE:
        return True
    try:
        schema = replicate.models.get(model).latest_version.openapi_schema
        fields[model] = set(schema["components"]["schemas"]["Input"]["properties"])
        return True
    except Exception as exc:
        print(f"  skipped {model}: {type(exc).__name__}: {str(exc).splitlines()[0][:120] if str(exc) else ''}")
        return False


def clean(raw: str) -> list[str]:
    return [ln.strip().strip('"\u201c\u201d*').strip() for ln in raw.splitlines() if ln.strip()][:6]


def write_sentences(n: int) -> list[str]:
    """Ask for the sentences in the terminal. An empty line ends early."""
    print(f"Write up to {n} sentences of your own, as you would on the site. They go to Replicate.")
    print("Keep what you mean by them to yourself: the page asks for that later, and it stays in your browser.\n")
    mine: list[str] = []
    while len(mine) < n:
        print(f"{len(mine) + 1}. ", end="", flush=True)
        try:
            line = input().strip()
        except EOFError:
            break
        if not line:
            break
        if len(line) > 500:
            print("   That is over 500 characters, the site's limit. Try a shorter one.")
        elif line in mine:
            print("   You already wrote that one.")
        else:
            mine.append(line)
    return mine


SMALL_WORDS = set("about after along amid amidst and are but for from has hint his her into its like more not over sense that the their them then there these they this through too undertones was were while with within".split())


def came_back(flowers: list[dict]) -> list[dict]:
    """For each way of asking: which words, species and petal colours turned up again across repeats. Counted, not judged."""
    groups: dict[str, list[dict]] = {}
    for f in flowers:
        groups.setdefault(f["who"], []).append(f)
    out = []
    for who, group in sorted(groups.items()):
        said = Counter(w for f in group for w in set(re.findall(r"[^\W\d_]{3,}", (f["read"] or "").lower())) - SMALL_WORDS)
        species = Counter(f["spec"]["flower"]["species"] for f in group if f["spec"]["flower"].get("species"))
        out.append({"who": who, "of": len(group), "words": [[w, n] for w, n in said.most_common() if n > 1], "species": species.most_common(),
                    "colours": [[f["spec"]["flower"]["palette"][k] for k in ("secondary", "primary")] for f in group]})
    return out


def make_flower(model: str, which: str, kind: str, words: str, poem: list[str], turn: int = 0) -> dict:
    job.model, job.turn = model, turn
    if kind == "chance":
        spec = chance_flower(f"{words}|{turn}")
    elif kind == "open":
        spec = flower_spec.generate_open_flower(words, "\n".join(poem))
        spec["made"]["model"] = model
    else:
        spec = flower_spec.generate_flower_spec(words, "\n".join(poem))
    return {"model": model, "prompt": which, "kind": kind, "words": words, "poem": poem, "spec": spec, "turn": turn}


def report(results: list[dict], missing: list[tuple], sentences: list[str], out: Path, dry: bool) -> Path:
    cases = []
    for words in sentences:
        mine = [r for r in results if r["words"] == words]
        flowers = [{"id": f'{r["model"]}|{r["prompt"]}|{r["kind"]}' + (f'|{r["turn"]}' if r.get("turn") else ""), "who": "chance flower \u00b7 no AI" if r["kind"] == "chance" else f'{r["kind"]} flower \u00b7 {r["model"]}' + (f' \u00b7 {r["prompt"]} haiku prompt' if r["prompt"] != "current" else ""),
                    "spec": {k: r["spec"][k] for k in ("schema", "seed", "flower")}, "read": r["spec"]["interpretation"]["summary"], "why": r["spec"]["rationale"]} for r in mine]
        poems = {f'{r["model"]}|{r["prompt"]}|haiku': {"id": f'{r["model"]}|{r["prompt"]}|haiku', "who": f'haiku \u00b7 {r["model"]} \u00b7 {r["prompt"]} prompt', "poem": r["poem"]} for r in mine}
        poems = list(poems.values())
        random.Random(words).shuffle(flowers)
        random.Random(words).shuffle(poems)
        if mine:
            cases.append({"words": words, "flowers": flowers, "poems": poems, "missing": [why for w, why in missing if w == words],
                          "again": came_back(flowers) if any(r.get("turn") for r in mine) else []})
    data = json.dumps(cases, ensure_ascii=False).replace("<", "\\u003c")
    page = os.path.relpath(ROOT.parent / "bloom-frontend" / "index.html", out).replace(os.sep, "/")
    notice = "<p class=dry>Dry run: every poem and flower here is made up. It only shows that the page works.</p>" if dry else ""
    target = out / "index.html"
    target.write_text(TEMPLATE.replace("__DATA__", data).replace("__PAGE__", html.escape(page)).replace("__NOTICE__", notice), encoding="utf-8")
    return target


TEMPLATE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>What did you mean?</title>
<style>
body{margin:0;padding:32px clamp(16px,4vw,56px) 80px;background:#f3efe4;color:#1d271f;font:16px/1.5 system-ui,sans-serif}
h1{font-size:clamp(1.6rem,3vw,2.5rem);line-height:1.15;letter-spacing:-.02em;margin:.2em 0 .5em;max-width:24em;overflow-wrap:anywhere}h2{font-size:1.1rem;margin:1.6em 0 .4em}
nav{display:flex;gap:8px;align-items:center;flex-wrap:wrap}button{font:inherit;font-size:.9rem;padding:9px 16px;min-height:44px;border-radius:99px;border:1px solid #1d271f55;background:#fff8;color:inherit;cursor:pointer}
button[aria-pressed=true],.go{background:#1d271f;color:#f6f3e8}button:disabled{opacity:.4;cursor:default}
textarea{display:block;box-sizing:border-box;width:100%;max-width:640px;min-height:120px;margin:10px 0 16px;padding:14px;border-radius:16px;border:1px solid #1d271f55;background:#fff9;font:inherit;color:inherit}
.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,300px),380px));gap:20px;margin:16px 0 28px}
article{background:#fff9;border-radius:20px;overflow:hidden}.f{height:400px;overflow:hidden}iframe{border:0;width:100%;height:560px;pointer-events:none}
.t{padding:16px 18px 18px;display:grid;gap:10px}.p{font-size:1.15rem;font-weight:600;line-height:1.35;margin:0}.p span{display:block}
.r{font-size:.9rem;color:#435046;margin:0;overflow-wrap:anywhere}.dry{background:#ffe3a3;padding:10px 16px;border-radius:12px}table{border-collapse:collapse;margin:12px 0}td,th{text-align:left;padding:8px 18px 8px 0;border-bottom:1px solid #1d271f22}
</style><p>Bloom \u00b7 what did you mean?</p>__NOTICE__<main id=app></main><script>
const D=__DATA__,PAGE="__PAGE__",KEY="bloom-meant:"+location.pathname,HOW=["Far from it","Partly","Close","Not what I meant, but it showed me something"];
let i=0,S={meant:{},how:{}};try{S=Object.assign(S,JSON.parse(localStorage[KEY]||"{}"))}catch(e){}
const app=document.getElementById("app"),save=()=>{try{localStorage[KEY]=JSON.stringify(S)}catch(e){}},el=(t,p={},...k)=>{const n=Object.assign(document.createElement(t),p);n.append(...k);return n};
const id=(c,x)=>c.words+"|"+x.id,go=n=>{i=n;draw();scrollTo(0,0)},said=c=>el("h1",{textContent:"\u201c"+c.words+"\u201d"}),lines=x=>el("p",{className:"p"},...x.poem.map(l=>el("span",{textContent:l}))),note=t=>el("p",{className:"r",textContent:t});
function rate(c,x){const n=el("nav",{ariaLabel:"How close is this to what you meant?"});HOW.forEach((h,k)=>{const b=el("button",{textContent:h,onclick:()=>{const v=id(c,x);S.how[v]=S.how[v]===k?undefined:k;save();[...n.children].forEach((q,m)=>q.setAttribute("aria-pressed",S.how[v]===m))}});b.setAttribute("aria-pressed",S.how[id(c,x)]===k);n.append(b)});return n}
const flower=(x,n)=>el("div",{className:"f"},el("iframe",{loading:"lazy",title:"Flower "+n,src:PAGE+"?look=glass&t=30&sky=day&bare=1&life=864000&spec="+encodeURIComponent(JSON.stringify(x.spec))}));
function draw(){
 if(i>=D.length)return end();const c=D[i];app.replaceChildren(note(`Sentence ${i+1} of ${D.length}`),said(c));
 if(!S.meant[c.words]){const t=el("textarea",{id:"meant"}),b=el("button",{className:"go",textContent:"Show the flowers",disabled:true,onclick:()=>{S.meant[c.words]=t.value.trim();save();go(i)}});t.oninput=()=>b.disabled=!t.value.trim();
  app.append(el("label",{htmlFor:"meant",textContent:"Before you see anything: what did you mean by this?"}),t,note("This stays in this browser. It is not sent to anyone."),el("p"),el("nav",{},el("button",{textContent:"Back",disabled:!i,onclick:()=>go(i-1)}),b));return}
 const f=el("div",{className:"g"}),p=el("div",{className:"g"});
 c.flowers.forEach((x,n)=>f.append(el("article",{},flower(x,n+1),el("div",{className:"t"},rate(c,x)))));if(c.missing.length)f.append(note(c.missing.length+" flower could not be drawn. The last page says why."));c.poems.forEach(x=>p.append(el("article",{},el("div",{className:"t"},lines(x),rate(c,x)))));
 app.append(note("You meant: "+S.meant[c.words]),el("h2",{textContent:"How close is each flower to what you meant?"}),f,el("h2",{textContent:"And the haiku?"}),p,
  el("nav",{},el("button",{textContent:"Back",disabled:!i,onclick:()=>go(i-1)}),el("button",{className:"go",textContent:i<D.length-1?"Next sentence":"Show what the AI assumed",onclick:()=>go(i+1)})))}
function again(c){if(!c.again.length)return[];const sw=k=>{const d=el("span");d.style.cssText=`display:inline-block;width:44px;height:28px;border-radius:8px;margin-right:6px;background:linear-gradient(90deg,${k[0]},${k[1]})`;return d};
 return[el("h2",{textContent:"What came back when asked again"}),el("div",{className:"g"},...c.again.map(a=>el("article",{},el("div",{className:"t"},note(a.who+" \u00b7 "+a.of+" times"),
  el("p",{className:"p"},...(a.words.length?a.words.map(([w,n])=>el("span",{textContent:`${w}: ${n} of ${a.of}`})):[el("span",{textContent:"No word came back."})])),note(a.species.length?"Species: "+a.species.map(([w,n])=>w+" "+n).join(", "):"No species: it shapes each flower itself."),el("div",{},...a.colours.map(sw))))))]}
function end(){const T={};D.forEach(c=>[...c.flowers,...c.poems].forEach(x=>{const t=T[x.who]??=[0,0,0,0],v=S.how[id(c,x)];if(v!==undefined)t[v]++}));
 app.replaceChildren(el("h1",{textContent:"What you meant, and what the AI assumed"}));
 D.forEach(c=>{const g=el("div",{className:"g"}),mark=x=>HOW[S.how[id(c,x)]]||"not answered";
  [...c.flowers].sort((a,b)=>a.who<b.who?-1:a.who>b.who?1:0).forEach((x,n)=>g.append(el("article",{},flower(x,n+1),el("div",{className:"t"},note(x.who),el("p",{className:"p",textContent:x.read||"(it gave no reading)"}),note(x.why),note("You said: "+mark(x))))));
  c.poems.forEach(x=>g.append(el("article",{},el("div",{className:"t"},note(x.who),lines(x),note("You said: "+mark(x))))));app.append(said(c),note("You meant: "+(S.meant[c.words]||"not written")),...again(c),g,...c.missing.map(m=>note("Missing: "+m)))});
 app.append(el("h2",{textContent:"Your answers, counted"}),el("table",{},el("tr",{},...["Made by",...HOW].map(h=>el("th",{textContent:h}))),...Object.entries(T).map(([w,t])=>el("tr",{},...[w,...t].map(v=>el("td",{textContent:v}))))),el("button",{textContent:"Back to the sentences",onclick:()=>go(0)}))}
draw()</script></html>"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--n", type=int, help="how many sentences to write (3, or 1 with --repeat)")
    ap.add_argument("--repeat", type=int, default=1, help="how many flowers to make each way for the same sentence")
    ap.add_argument("--new", action="store_true", help="write new sentences instead of using your last ones")
    ap.add_argument("--models", default=LIVE, help='names on Replicate, or "all" for the built-in list')
    ap.add_argument("--prompts", default="current", help="current, new")
    ap.add_argument("--flowers", default="guided,open", help="guided, open, chance (made at random without AI, no cost)")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    if not 1 <= a.repeat <= 20:
        ap.error("--repeat takes 1 to 20")
    again = a.repeat > 1
    a.n = a.n or (1 if again else 3)
    if again:
        flower_spec._OPEN_TEMPERATURE = 0.8  # the guided flower's setting, so neither side varies more just because it was told to
    for stream in (sys.stdin, sys.stdout):  # Git Bash on Windows sends UTF-8 while Python may expect something else
        if hasattr(stream, "reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8", errors="replace")
    if not a.dry_run and not os.environ.get("REPLICATE_API_TOKEN"):
        print("REPLICATE_API_TOKEN is missing. Add it to bloom-backend/.env and run this again.")
        return 1
    call = pretend if a.dry_run else ask
    split = lambda text: [x.strip() for x in text.split(",") if x.strip()]  # noqa: E731
    models, prompts, kinds = MODELS if a.models == "all" else split(a.models), split(a.prompts), split(a.flowers)
    if set(prompts) - set(PROMPTS) or set(kinds) - {"guided", "open", "chance"}:
        ap.error("--prompts takes current,new and --flowers takes guided,open,chance")
    if not a.dry_run:
        models = [m for m in models if find(m)]
    flower_spec._call_model = lambda prompt: call(job.model, prompt, system=flower_spec._system_prompt(), temperature=0.8)

    flower_spec._call_open = lambda prompt: call(job.model, prompt, system=flower_spec._open_prompt(), temperature=flower_spec._OPEN_TEMPERATURE)

    out = (a.out or ROOT / "compare-out" / (("dry-run-repeat" if again else "dry-run") if a.dry_run else ("repeat" if again else "real"))).resolve()
    out.mkdir(parents=True, exist_ok=True)
    kept_sentences = out / "sentences.json"
    if a.dry_run and not a.new:
        sentences = [f"Made-up sentence number {i + 1}." for i in range(a.n)]
    elif kept_sentences.exists() and not a.new:
        sentences = json.loads(kept_sentences.read_text(encoding="utf-8"))
        print("Using the sentences you wrote before. Add --new to write others.")
    else:
        sentences = write_sentences(a.n)
        if not sentences:
            print("Nothing written, so nothing was sent.")
            return 1
        kept_sentences.write_text(json.dumps(sentences, ensure_ascii=False), encoding="utf-8")

    def keep(parts: tuple, work):
        """Finished answers are kept, so running again only fills in what is missing."""
        path = out / f"{hashlib.sha1('|'.join(parts).encode()).hexdigest()[:16]}.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        made = work()
        path.write_text(json.dumps(made, ensure_ascii=False), encoding="utf-8")
        return made

    def haiku(m, p, w):
        return keep(("haiku", m, PROMPTS[p], w), lambda: clean(call(m, PROMPTS[p].replace("{emotion_text}", w), short=True)))

    def flower(m, p, k, w, poem, turn):
        system = flower_spec._open_prompt() if k == "open" else flower_spec._system_prompt()
        return keep((m, PROMPTS[p], k, system, w, "\n".join(poem), *([f"turn {turn}"] if turn else [])), lambda: make_flower(m, p, k, w, poem, turn))

    wanted = [(m, p, w) for w in sentences for m in models for p in prompts]
    print(f"About {len(wanted) * (1 + sum(k != "chance" for k in kinds) * a.repeat)} model calls, fewer if some are already done. This can take a few minutes.")
    done, failed, missing = [], 0, []
    problems = out / "problems.json"
    problems.unlink(missing_ok=True)
    refusals = []
    with ThreadPoolExecutor(4) as pool:
        # the haiku comes first and is shared, so the two flowers for a sentence differ only in how they were asked for
        flowers = []
        for t, f in [(t, pool.submit(haiku, *t)) for t in wanted]:
            try:
                poem = f.result()
                flowers += [((t[0], t[1], k), pool.submit(flower, t[0], t[1], k, t[2], poem, i), t[2]) for i in range(a.repeat) for k in kinds]
            except Exception as exc:
                failed += 1
                print(f"  haiku failed ({t[0]}): {str(exc)[:160]}")
        for t, f, words in flowers:
            try:
                done.append(f.result())
            except Exception as exc:
                failed += 1
                missing.append((words, f"{t[2]} flower ({t[0]}): {str(exc)[:300]}"))
                refusals.append({"flower": t, "words": words, "problem": str(exc), "replies": getattr(exc, "refused", [])})
                print(f"  flower failed ({' / '.join(t)}): {str(exc)[:300]}")
    if refusals:
        problems.write_text(json.dumps(refusals, ensure_ascii=False, indent=1), encoding="utf-8")
        print("What the AI replied, for finding the cause:", problems)
    print(f"{len(done)} flowers finished, {failed} failed" + (". Without --new, run the same command again to retry those." if failed else ""))
    if done:
        print("Open this page in your browser:", report(done, missing, sentences, out, a.dry_run))
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
