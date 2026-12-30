"""Fetch the study answers and count them. Costs nothing and changes nothing.

Run from bloom-backend. STUDY_TOKEN must be in .env, the same value as in Render; it is never printed.
    python tools/study_results.py                    every place
    python tools/study_results.py --leave-out trial  without the trial run
    python tools/study_results.py --last 3           also show the three newest answers in full
Saves compare-out/study/answers.csv, which git ignores. It holds people's sentences: do not share it.
"""

import argparse
import csv
import io
import os
import sys
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
NAMES = {"far": "Far from it", "partly": "Partly", "close": "Close", "showed": "Not what I meant, but it showed me something"}


def margin(k: int, n: int) -> tuple[int, int]:
    """Where the true share probably lies, in percent (95%, Wilson)."""
    z, p = 1.96, k / n
    mid, half = p + z * z / (2 * n), z * ((p * (1 - p) + z * z / (4 * n)) / n) ** 0.5
    return round(100 * (mid - half) / (1 + z * z / n)), round(100 * (mid + half) / (1 + z * z / n))


def summary(rows: list[dict]) -> str:
    done = [r for r in rows if r["finished"]]
    out = [f"{len(rows)} people grew a flower, {len(done)} finished the questions.",
           "Places: " + (", ".join(f"{p} {n}" for p, n in Counter(r["place"] for r in done).most_common()) or "none yet")]
    for what in ("poem", "flower"):
        said = Counter(r[f"{what}_close"] for r in done if r[f"{what}_close"])
        total = sum(said.values())
        out.append(f"\nThe {what}:")
        for key, name in NAMES.items():
            if total:
                lo, hi = margin(said[key], total)
                out.append(f"  {name}: {said[key]} of {total} ({round(100 * said[key] / total)}%, probably between {lo}% and {hi}%)")
    out.append(f"\n{sum(r['may_quote'] == 'yes' for r in done)} people said they may be quoted. Quote no one else.")
    return "\n".join(out)


def newest(rows: list[dict], n: int) -> str:
    out = []
    for r in rows[-n:]:
        out.append("\n".join([
            f"--- {r['started'][:16].replace('T', ' ')} UTC, {r['place']}{'' if r['finished'] else ' (not finished)'}",
            f"They wrote:     {r['sentence']}",
            f"They felt:      {r['feeling'] or '(no answer)'}",
            f"The poem:       {' / '.join(r['poem'].splitlines())}",
            f"The AI noticed: {r['ai_reading']}",
            f"Its reason:     {r['ai_why']}",
            f"Poem: {NAMES.get(r['poem_close'], '(no answer)')}   Flower: {NAMES.get(r['flower_close'], '(no answer)')}",
            f"They added:     {r['note'] or '(nothing)'}"]))
    return "\n\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", default="https://bloom-backend-s4r8.onrender.com")
    ap.add_argument("--leave-out", nargs="*", default=[], metavar="PLACE")
    ap.add_argument("--last", type=int, default=0, metavar="N", help="also show the N newest answers in full")
    a = ap.parse_args()
    load_dotenv(ROOT / ".env")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")      # people write in every script; Windows would stop at the first
    token = os.environ.get("STUDY_TOKEN", "").strip()
    if not token:
        print("STUDY_TOKEN is missing. Add it to bloom-backend/.env and run this again.")
        return 1
    try:
        with urllib.request.urlopen(urllib.request.Request(a.api.rstrip("/") + "/api/study/export", headers={"X-Study-Token": token}), timeout=120) as reply:
            text = reply.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        print("The server refused: is STUDY_TOKEN the same in Render and here?" if exc.code == 403 else f"The server answered {exc.code}.")
        return 1
    except urllib.error.URLError as exc:
        print(f"Could not reach the server: {exc.reason}")
        return 1
    folder = ROOT / "compare-out" / "study"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "answers.csv").write_text(text, encoding="utf-8-sig", newline="")
    rows = [r for r in csv.DictReader(io.StringIO(text)) if r["place"] not in a.leave_out]
    print(summary(rows))
    if a.last > 0:
        print("\n" + newest(rows, a.last))
    print(f"\nEvery answer: {folder / 'answers.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
