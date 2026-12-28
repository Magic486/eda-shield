"""Small public sentence classification check; no cloud calls or EDA writes."""

import argparse
from pathlib import Path
from time import monotonic

from eda_shield.common import Stop, load, pretty, save
from eda_shield.examples import sample
from eda_shield.intent import ENCODER_ID, ENCODER_REV, Encoder, classify, select
from eda_shield.review import review


def run(directory=None):
    start = monotonic()
    enc = Encoder(directory)
    ready = monotonic()
    inputs = load(Path(__file__).with_name("intent-sentences.json"))
    scores = enc.scores([text for text, _ in inputs])
    records = []
    for (text, expected), row in zip(inputs, scores):
        result = classify(row)
        records.append(
            {
                "query": text,
                "expected": expected,
                "predicted": result,
                "correct": expected == result,
                "similarity": {k: round(v, 4) for k, v in row.items()},
            }
        )
    checks = {}
    for name in ("allow", "locked", "ask"):
        task, _, revision = sample(name)
        try:
            proposal = select(task.preview(), records[0]["predicted"])
            checks[name] = review(task, proposal, revision).code
        except Stop as exc:
            checks[name] = exc.code
    return {
        "encoder": ENCODER_ID,
        "revision": ENCODER_REV,
        "count": len(records),
        "correct": sum(int(r["correct"]) for r in records),
        "results": records,
        "first_query_replay": checks,
        "cold_load_seconds": round(ready - start, 2),
        "batch_seconds": round(monotonic() - ready, 2),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--encoder")
    parser.add_argument("--out")
    args = parser.parse_args()
    report = run(args.encoder)
    if args.out:
        save(args.out, report)
    print(pretty(report), end="")
