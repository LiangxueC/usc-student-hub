"""Measure syllabus extraction against the answer keys.

From backend/, with GEMINI_API_KEY set in .env:
    python -m eval.run                  samples/ and real/, once each
    python -m eval.run --runs 3         repeat, because Gemini's answers vary
    python -m eval.run scanned          only samples whose name contains "scanned"
    python -m eval.run --rescore NAME   score results/NAME.json again without calling Gemini

It uploads each PDF through the app's real /upload-syllabus/ route, with only the
sign-in check skipped. So the score covers the whole pipeline, and the same
command measures any branch.
"""
import argparse
import json
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from app.dependencies import get_verified_token
from eval.score import score, total
from main import app

HERE = Path(__file__).parent
RESULTS = HERE / "results"
quota_reached = threading.Event()


def find_samples(only: list[str]) -> list[Path]:
    pdfs = sorted(HERE.glob("samples/*.pdf")) + sorted(HERE.glob("real/*.pdf"))
    unlabeled = [p.name for p in pdfs if not p.with_suffix(".json").exists()]
    if unlabeled:
        print("Skipping PDFs with no answer key:", ", ".join(unlabeled))
    return [p for p in pdfs if p.name not in unlabeled and (not only or any(o in p.stem for o in only))]


class QuotaReached(Exception):
    """The live site may share this key, so don't keep trying."""


def upload(client: TestClient, pdf: Path) -> dict:
    if quota_reached.is_set():
        raise QuotaReached
    started = time.time()
    for wait in (10, 30, None):
        r = client.post("/upload-syllabus/", files={"file": (pdf.name, pdf.read_bytes(), "application/pdf")})
        if r.status_code == 502 and re.search(r"\b429\b", r.text):
            quota_reached.set()
            raise QuotaReached(r.text)
        busy = r.status_code == 502 and re.search(r"\b503\b", r.text)
        if not busy or wait is None:
            break
        time.sleep(wait)
        started = time.time()
    result = {"sample": f"{pdf.parent.name}/{pdf.stem}", "seconds": round(time.time() - started, 1)}
    if r.status_code == 200 and isinstance(r.json(), dict):
        return result | {"output": r.json(), "error": None}
    return result | {"output": {}, "error": f"{r.status_code}: {r.text[:300]}"}


def report(results: list[dict]) -> None:
    scored = []
    for r in results:
        s = score(json.loads((HERE / f"{r['sample']}.json").read_text(encoding="utf-8")), r["output"])
        scored.append(s)
        due = s["fields"]["due_dates"]
        print(f"\n{r['sample']}  ({r['seconds']}s, {due['right']}/{due['expected']} due dates)")
        if r["error"]:
            print(f"  FAILED {r['error']}")
        else:
            for e in s["errors"]:
                print(f"  - {e}")
    print(f"\n{'Field':<15}{'Right':>12}{'':>7}{'Made up':>10}")
    for field, t in total(scored).items():
        share = f"{t['right'] / t['expected']:.0%}" if t["expected"] else "-"
        print(f"{field:<15}{t['right']:>6} / {t['expected']:<4}{share:>6}{t['extra'] or '':>10}")
    failed = sum(bool(r["error"]) for r in results)
    print(f"\n{len(results)} uploads, {failed} failed. A failed upload counts as everything wrong.")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("only", nargs="*")
    p.add_argument("--runs", type=int, default=1)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--rescore")
    args = p.parse_args()

    if args.rescore:
        report(json.loads((RESULTS / f"{args.rescore}.json").read_text(encoding="utf-8")))
        return

    samples = find_samples(args.only)
    if not samples:
        p.error("no samples match")
    app.dependency_overrides[get_verified_token] = lambda: "eval"
    client = TestClient(app)
    with ThreadPoolExecutor(args.workers) as pool:
        jobs = [pool.submit(upload, client, pdf) for pdf in samples * args.runs]
    results = [j.result() for j in jobs if not j.exception()]
    for j in jobs:
        if j.exception() and not isinstance(j.exception(), QuotaReached):
            raise j.exception()
    if quota_reached.is_set():
        print(f"STOPPED: Gemini's quota ran out. Only {len(results)} of {len(jobs)} uploads are scored below.")
        # The quota's name says whether it is per minute or per day
        print("\n".join({str(j.exception())[:1500] for j in jobs if j.exception() and str(j.exception())}))

    RESULTS.mkdir(exist_ok=True)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=HERE, capture_output=True, text=True).stdout.strip()
    name = f"{datetime.now():%Y%m%d-%H%M%S}-{commit or 'unknown'}"
    (RESULTS / f"{name}.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    report(results)
    print(f"Saved as {name}")


if __name__ == "__main__":
    main()
