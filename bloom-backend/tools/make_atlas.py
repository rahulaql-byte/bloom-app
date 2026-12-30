"""Emotional Atlas: one sentence, answered by the AI many times, laid out as one field of flowers.

You write a sentence and what you meant by it. Only the sentence goes to the AI (through Replicate). What you meant is
written into the finished page, where it stays hidden until a visitor asks for it: share the page only if that is fine.
The same number of flowers is made by chance, without AI, for comparison. Those cost nothing.

Run from bloom-backend (needs REPLICATE_API_TOKEN in .env; it is never printed or saved):
    python tools/make_atlas.py                 a first look: 10 flowers, 10 paid calls
    python tools/make_atlas.py --count 100     the full field; the first 10 are kept, so 90 more calls
    python tools/make_atlas.py --new           another sentence, in its own folder
    python tools/make_atlas.py --dry-run       made-up answers, no key, no cost
Results go to bloom-backend/compare-out/atlas/, which git ignores. Each folder there is a whole small website.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import compare_models as cm  # noqa: E402
from chance import chance_flower  # noqa: E402

flower_spec, ROOT = cm.flower_spec, cm.ROOT
_live_call = flower_spec._call_open


def patient_call(prompt: str) -> str:
    """The live call, waiting when Replicate asks us to slow down."""
    for attempt in range(6):
        try:
            return _live_call(prompt)
        except Exception as exc:
            if attempt == 5 or not ("429" in str(exc) or "throttl" in str(exc).lower()):
                raise
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("unreachable")


def ask_line(question: str) -> str:
    print(question + "\n> ", end="", flush=True)
    try:
        return input().strip()
    except EOFError:
        return ""


def words_said(readings: list[str]) -> list[list]:
    """How many answers used each word, most used first. Counted, not judged."""
    said = Counter(w for r in readings for w in set(re.findall(r"[^\W\d_]{3,}", r.lower())) - cm.SMALL_WORDS)
    return [[w, n] for w, n in sorted(said.items(), key=lambda x: (-x[1], x[0]))[:12] if n > 1]


def write_page(folder: Path, about: dict, answers: list[dict], refused: int, dry: bool) -> Path:
    def pack(spec):
        return {"spec": {k: spec[k] for k in ("schema", "seed", "flower")}, "read": spec["interpretation"]["summary"], "why": spec["rationale"]}

    data = {
        "sentence": about["sentence"], "meant": about["meant"], "dry": dry, "refused": refused,
        "answers": [pack(a["spec"]) for a in answers],
        "chance": [pack(chance_flower(f"{about['sentence']}|{i}")) for i in range(len(answers))],
        "words": words_said([a["spec"]["interpretation"]["summary"] for a in answers]),
        "made": {"model": answers[0]["spec"]["made"]["model"], "temperature": answers[0]["spec"]["made"]["temperature"],
                 "prompt": answers[0]["spec"]["made"]["prompt_sha256"][:12], "day": max(a["spec"]["made"]["at"] for a in answers)[:10]},
    }
    (folder / "data.js").write_text("window.ATLAS = " + json.dumps(data, ensure_ascii=False).replace("<", "\\u003c") + ";\n", encoding="utf-8")
    shutil.copyfile(Path(__file__).with_name("atlas_page.html"), folder / "index.html")
    shutil.copyfile(ROOT.parent / "bloom-frontend" / "index.html", folder / "flower.html")
    return folder / "index.html"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--count", type=int, default=10, help="how many times the AI answers (1 to 300)")
    ap.add_argument("--new", action="store_true", help="write another sentence")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    if not 1 <= a.count <= 300:
        ap.error("--count takes 1 to 300")
    for stream in (sys.stdin, sys.stdout):
        if hasattr(stream, "reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8", errors="replace")
    if not a.dry_run and not os.environ.get("REPLICATE_API_TOKEN"):
        print("REPLICATE_API_TOKEN is missing. Add it to bloom-backend/.env and run this again.")
        return 1

    home = (a.out or ROOT / "compare-out" / ("dry-run-atlas" if a.dry_run else "atlas")).resolve()
    home.mkdir(parents=True, exist_ok=True)
    latest = home / "latest.txt"
    if latest.exists() and not a.new:
        folder = home / latest.read_text(encoding="utf-8").strip()
        about = json.loads((folder / "answers" / "about.json").read_text(encoding="utf-8"))
        print(f"Your sentence: {about['sentence']}\nAdd --new to use another one.")
    else:
        sentence = ask_line("Your sentence, as you would write it on the site (this goes to Replicate):")
        if not sentence or len(sentence) > 500:
            print("It needs 1 to 500 characters. Nothing was sent.")
            return 1
        meant = ask_line("What did you mean by it? (never sent to the AI; hidden in the page until a visitor asks)")
        about = {"sentence": sentence, "meant": meant}
        folder = home / hashlib.sha1(sentence.encode()).hexdigest()[:10]
        (folder / "answers").mkdir(parents=True, exist_ok=True)
        (folder / "answers" / "about.json").write_text(json.dumps(about, ensure_ascii=False), encoding="utf-8")
        latest.write_text(folder.name, encoding="utf-8")

    flower_spec._call_open = patient_call
    if a.dry_run:
        flower_spec._call_open = lambda prompt: cm.pretend("dry-run", prompt, system=flower_spec._open_prompt())
    version = hashlib.sha256(f"{flower_spec._MODEL}|{flower_spec._OPEN_TEMPERATURE}|{flower_spec._open_prompt()}".encode()).hexdigest()[:10]

    def answer(i: int) -> dict:
        kept = folder / "answers" / f"{version}-{i:03d}.json"
        if kept.exists():
            return json.loads(kept.read_text(encoding="utf-8"))
        cm.job.turn = i + 1
        made = {"spec": flower_spec.generate_open_flower(about["sentence"], "")}
        kept.write_text(json.dumps(made, ensure_ascii=False), encoding="utf-8")
        return made

    todo = [i for i in range(a.count) if not (folder / "answers" / f"{version}-{i:03d}.json").exists()]
    print(f"{a.count} flowers, {len(todo)} still to ask for: about {len(todo)} paid calls." if not a.dry_run else f"{a.count} made-up flowers.")
    got, problems = {}, {}
    with ThreadPoolExecutor(4) as pool:
        waiting = {pool.submit(answer, i): i for i in range(a.count)}
        for n, f in enumerate(as_completed(waiting), 1):
            try:
                got[waiting[f]] = f.result()
            except Exception as exc:
                problems[waiting[f]] = str(exc)[:200]
            if n % 10 == 0 or n == a.count:
                print(f"  {n} of {a.count}", flush=True)
    refused = sum("Open flower generation failed" in p for p in problems.values())
    for text, n in Counter(problems.values()).most_common(3):
        print(f"  {n} not made: {text}")
    if problems:
        print("Run the same command again to ask for the missing ones.")
    if not got:
        return 1
    print("Open this page in your browser:", write_page(folder, about, [got[i] for i in sorted(got)], refused, a.dry_run))
    return 0


if __name__ == "__main__":
    sys.exit(main())
