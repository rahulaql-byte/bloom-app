"""Blind comparison: which model and which haiku prompt understands a feeling nobody has named?

It uses the same steps as the live backend (poem, then flower) and touches no database, route or deployed file.
Results go to bloom-backend/compare-out/, with a page where you choose favourites before seeing who made them.

Run from bloom-backend (needs REPLICATE_API_TOKEN in .env; it is never printed or saved):
    python tools/compare_models.py --dry-run       made-up answers, no key, no cost
    python tools/compare_models.py                 the small run: today's model, 3 sentences, guided and open flowers (12 calls)
    python tools/compare_models.py --n 12          the same with every sentence
    python tools/compare_models.py --models all --prompts current,new --n 12      everything (384 calls)
"guided" is the flower with species and an emotion guide; "open" is the one the model shapes by itself.
Finished answers are kept, so running it again only fills in what is missing.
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
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

import replicate  # noqa: E402

import ai_pipeline  # noqa: E402
import flower_spec  # noqa: E402

LIVE = flower_spec._MODEL
# Names on Replicate change. Each is looked up before the run, and one that is not there is skipped with a note.
MODELS = [LIVE, "anthropic/claude-4.5-sonnet", "openai/gpt-5", "google/gemini-2.5-pro"]

# None of these names its feeling. "hidden" is one fair reading, shown only after you have chosen.
CASES = [
    ("I still set out two cups in the morning.", "grief, habit, love"),
    ("She laughed at my joke and I walked home the long way.", "new love, giddiness"),
    ("Dad called. He asked about the weather for twenty minutes.", "tenderness, things unsaid"),
    ("I deleted the draft again. It was only three words.", "longing, fear, regret"),
    ("Everyone clapped, and I kept looking for the door.", "feeling like a fraud, exposure"),
    ("The scan was clear. I sat in the car park for an hour.", "relief, shock"),
    ("He said sorry, so I said it was fine.", "swallowed anger, resignation"),
    ("My daughter tied her own shoes today.", "pride, loss"),
    ("The new flat has good light. I haven't unpacked.", "uncertainty, not belonging yet"),
    ("I turned my phone face down and ate the whole mango over the sink.", "joy, freedom"),
    ("They gave my desk to someone else before I had finished clearing it.", "humiliation, anger"),
    ("fine", "flatness, a closed door"),
]

PROMPTS = {"current": ai_pipeline._HAIKU_PROMPT, "new": (ROOT / "prompts" / "haiku_candidate.txt").read_text(encoding="utf-8")}
STOCK = re.compile(r"\b(whisper\w*|cherry blossoms?|snow\w*|moonlight|petals?|gentle|softly|silen\w+|heart|soul|tears?)\b", re.I)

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
    rnd = random.Random(model + prompt)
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


def make(call, model: str, which: str, kind: str, words: str) -> dict:
    started = time.time()
    poem = clean(call(model, PROMPTS[which].replace("{emotion_text}", words), short=True))
    poem_seconds = time.time() - started
    job.model = model
    if kind == "open":
        spec = flower_spec.generate_open_flower(words, "\n".join(poem))
        spec["made"]["model"] = model
    else:
        spec = flower_spec.generate_flower_spec(words, "\n".join(poem))
    return {"model": model, "prompt": which, "kind": kind, "words": words, "poem": poem, "spec": spec,
            "seconds": [round(poem_seconds, 1), round(time.time() - started - poem_seconds, 1)]}


def report(results: list[dict], out: Path, dry: bool) -> Path:
    cases = []
    for words, hidden in CASES:
        cards = [r for r in results if r["words"] == words]
        random.Random(words).shuffle(cards)
        if cards:
            cases.append({"words": words, "hidden": hidden, "cards": [{
                "poem": r["poem"], "who": f'{r["model"]} \u00b7 {r["prompt"]} poem prompt \u00b7 {r["kind"]} flower' + (" (live today)" if (r["model"], r["prompt"], r["kind"]) == (LIVE, "current", "guided") else ""),
                "spec": {k: r["spec"][k] for k in ("schema", "seed", "flower", "poem")}, "read": r["spec"]["interpretation"]["summary"], "why": r["spec"]["rationale"],
                "species": r["spec"]["flower"].get("species", "its own form"), "seconds": r["seconds"], "stock": sorted({m.group(0).lower() for m in STOCK.finditer(" ".join(r["poem"]))}),
                "lines": len(r["poem"])} for r in cards]})
    data = json.dumps(cases, ensure_ascii=False).replace("<", "\\u003c")
    page = os.path.relpath(ROOT.parent / "bloom-frontend" / "index.html", out).replace(os.sep, "/")
    notice = "<p class=dry>Dry run: every poem and flower here is made up. It only shows that the page works.</p>" if dry else ""
    target = out / "index.html"
    target.write_text(TEMPLATE.replace("__DATA__", data).replace("__PAGE__", html.escape(page)).replace("__NOTICE__", notice), encoding="utf-8")
    return target


TEMPLATE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Which one understood?</title>
<style>
body{margin:0;padding:32px clamp(16px,4vw,56px) 80px;background:#f3efe4;color:#1d271f;font:16px/1.5 system-ui,sans-serif}
h1{font-size:clamp(1.6rem,3vw,2.5rem);line-height:1.15;letter-spacing:-.02em;margin:.2em 0 .5em;max-width:24em}
nav{display:flex;gap:8px;align-items:center;flex-wrap:wrap}button{font:inherit;font-size:.9rem;padding:9px 16px;min-height:44px;border-radius:99px;border:1px solid #1d271f55;background:#fff8;color:inherit;cursor:pointer}
button[aria-pressed=true],.go{background:#1d271f;color:#f6f3e8}
#cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:20px;margin:24px 0}
article{background:#fff9;border-radius:20px;overflow:hidden;display:flex;flex-direction:column}
.f{height:360px;overflow:hidden;position:relative}iframe{border:0;width:100%;height:520px;pointer-events:none}
.t{padding:16px 18px 18px;display:flex;flex-direction:column;gap:10px;flex:1}.p{font-size:1.15rem;font-weight:600;line-height:1.35;margin:0}.p span{display:block}
.r{font-size:.86rem;color:#435046;margin:0}.dry{background:#ffe3a3;padding:10px 16px;border-radius:12px}table{border-collapse:collapse;margin:12px 0}td,th{text-align:left;padding:8px 18px 8px 0;border-bottom:1px solid #1d271f22}
</style><p>Bloom \u00b7 which one understood?</p>__NOTICE__<div id=app></div><script>
const D=__DATA__,PAGE="__PAGE__",KEY="bloom-compare:"+location.pathname;let i=0,votes={};try{votes=JSON.parse(localStorage[KEY]||"{}")}catch(e){}
const app=document.getElementById("app"),el=(t,p={},...k)=>{const n=Object.assign(document.createElement(t),p);n.append(...k);return n};
const vid=(c,k)=>c.words+"|"+k,save=()=>{try{localStorage[KEY]=JSON.stringify(votes)}catch(e){}};
function vote(c,k,who,b,all){const id=vid(c,k);votes[id]=votes[id]===who?undefined:who;save();draw(false)}
function draw(fresh=true){
 if(i>=D.length)return end();const c=D[i];
 if(!fresh){app.querySelectorAll("[data-k]").forEach(b=>b.setAttribute("aria-pressed",votes[vid(c,b.dataset.k)]===b.dataset.w));return}
 app.replaceChildren(el("p",{className:"r",textContent:`Sentence ${i+1} of ${D.length}. Choose the poem and the flower that understood this person best. Names stay hidden until the end.`}),el("h1",{textContent:"\u201c"+c.words+"\u201d"}));
 const g=el("div",{id:"cards"});
 c.cards.forEach((x,n)=>{const p=el("p",{className:"p"},...x.poem.map(l=>el("span",{textContent:l}))),f=el("iframe",{loading:"lazy",title:"Flower "+(n+1),src:PAGE+"?look=glass&t=30&sky=day&bare=1&spec="+encodeURIComponent(JSON.stringify(x.spec))});
  const b=(k,t)=>{const q=el("button",{textContent:t,onclick:()=>vote(c,k,x.who)});q.dataset.k=k;q.dataset.w=x.who;q.setAttribute("aria-pressed",votes[vid(c,k)]===x.who);return q};
  g.append(el("article",{},el("div",{className:"f"},f),el("div",{className:"t"},p,el("nav",{},b("poem","Best poem"),b("flower","Best flower")))))});
 app.append(g,el("nav",{},el("button",{textContent:"Back",disabled:!i,onclick:()=>{i--;draw();scrollTo(0,0)}}),el("button",{className:"go",textContent:i<D.length-1?"Next sentence":"Show who made what",onclick:()=>{i++;draw();scrollTo(0,0)}})))}
function end(){const T={};D.forEach(c=>c.cards.forEach(x=>{const t=T[x.who]??={poem:0,flower:0,n:0,s:0,stock:0,bad:0,sp:new Set};t.n++;t.s+=x.seconds[0]+x.seconds[1];t.stock+=x.stock.length>0;t.bad+=x.lines!==3;t.sp.add(x.species);for(const k of["poem","flower"])t[k]+=votes[vid(c,k)]===x.who}));
 const tb=el("table",{},el("tr",{},...["Made by","Best poem","Best flower","Used a stock image","Not three lines","Different species","Average seconds"].map(h=>el("th",{textContent:h}))));
 Object.entries(T).sort((a,b)=>b[1].poem+b[1].flower-a[1].poem-a[1].flower).forEach(([w,t])=>tb.append(el("tr",{},...[w,t.poem,t.flower,`${t.stock} of ${t.n}`,t.bad,t.sp.has("its own form")?"not used":t.sp.size,(t.s/t.n).toFixed(1)].map(v=>el("td",{textContent:v})))));
 app.replaceChildren(el("h1",{textContent:"Who made what"}),tb);
 D.forEach(c=>{app.append(el("h1",{textContent:"\u201c"+c.words+"\u201d"}),el("p",{className:"r",textContent:"One fair reading: "+c.hidden}));const g=el("div",{id:"cards"});c.cards.forEach(x=>g.append(el("article",{},el("div",{className:"t"},el("p",{className:"r",textContent:x.who}),el("p",{className:"p"},...x.poem.map(l=>el("span",{textContent:l}))),el("p",{className:"r",textContent:x.species+". "+x.read+" "+x.why})))));app.append(g)});
 app.append(el("button",{textContent:"Back to choosing",onclick:()=>{i=0;draw();scrollTo(0,0)}}))}
draw()</script></html>"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--n", type=int, default=3, help="how many of the 12 sentences")
    ap.add_argument("--models", default=LIVE, help='names on Replicate, or "all" for the built-in list')
    ap.add_argument("--prompts", default="current", help="current, new")
    ap.add_argument("--flowers", default="guided,open", help="guided, open")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    if not a.dry_run and not os.environ.get("REPLICATE_API_TOKEN"):
        print("REPLICATE_API_TOKEN is missing. Add it to bloom-backend/.env and run this again.")
        return 1
    call = pretend if a.dry_run else ask
    split = lambda text: [x.strip() for x in text.split(",") if x.strip()]  # noqa: E731
    models, prompts, kinds = MODELS if a.models == "all" else split(a.models), split(a.prompts), split(a.flowers)
    if set(prompts) - set(PROMPTS) or set(kinds) - {"guided", "open"}:
        ap.error("--prompts takes current,new and --flowers takes guided,open")
    if not a.dry_run:
        models = [m for m in models if find(m)]
    flower_spec._call_model = lambda prompt: call(job.model, prompt, system=flower_spec._system_prompt(), temperature=0.8)

    flower_spec._call_open = lambda prompt: call(job.model, prompt, system=flower_spec._open_prompt(), temperature=flower_spec._OPEN_TEMPERATURE)

    out = (a.out or ROOT / "compare-out" / ("dry-run" if a.dry_run else "real")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    todo = [(m, p, k, w) for w, _ in CASES[: a.n] for m in models for p in prompts for k in kinds]
    print(f"{len(todo)} poems and flowers, about {2 * len(todo)} model calls (fewer if some are already done)")
    done, failed = [], []

    def one(t):
        name = hashlib.sha1("|".join((t[0], PROMPTS[t[1]], t[2], flower_spec._open_prompt() if t[2] == "open" else flower_spec._system_prompt(), t[3])).encode()).hexdigest()[:16]
        kept = out / f"{name}.json"
        if kept.exists():
            return json.loads(kept.read_text(encoding="utf-8"))
        made = make(call, *t)
        kept.write_text(json.dumps(made, ensure_ascii=False), encoding="utf-8")
        return made

    with ThreadPoolExecutor(4) as pool:
        for t, f in [(t, pool.submit(one, t)) for t in todo]:
            try:
                done.append(f.result())
            except Exception as exc:
                failed.append(t)
                print(f"  failed: {t[0]} / {t[1]} / {t[2]} / {t[3][:40]}: {str(exc)[:160]}")
            print(f"\r{len(done) + len(failed)} of {len(todo)}", end="", flush=True)
    print(f"\n{len(done)} finished, {len(failed)} failed")
    if done:
        print("Open this page in your browser:", report(done, out, a.dry_run))
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
