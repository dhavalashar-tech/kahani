"""Analyse a CSV of mentions from the command line.

  python cli.py samples/chai_comments.csv --brand "Chaiwala Co." --provider claude --out result.json
"""

import argparse
import csv
import json

from kahani.engine import analyze
from kahani.schema import AnalyzeRequest, Mention


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--brand", required=True)
    ap.add_argument("--context")
    ap.add_argument("--provider", help="claude | gemini | ensemble | mock")
    ap.add_argument("--out")
    a = ap.parse_args()

    with open(a.csv, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    mentions = [Mention(id=r.get("id") or str(i + 1), text=r["text"], source=r.get("source"))
                for i, r in enumerate(rows)]
    res = analyze(AnalyzeRequest(brand=a.brand, brand_context=a.context,
                                 mentions=mentions, provider=a.provider))

    s = res.summary
    print(f"\n{s.brand}: {s.about_brand}/{s.total} mentions about the brand ({res.provider})")
    print(f"  positive {s.positive} | negative {s.negative} | neutral {s.neutral} | mixed {s.mixed}")
    print(f"  net sentiment {s.net_sentiment:+.2f} | avg score {s.avg_score:+.2f} | "
          f"sarcastic {s.sarcastic} | needs attention {s.needs_attention}")
    print(f"  languages {s.languages}")
    print("  praised:   " + ", ".join(f"{x.aspect} ({x.positive})" for x in s.top_praised))
    print("  complaints: " + ", ".join(f"{x.aspect} ({x.negative})" for x in s.top_complaints))
    for e in res.errors:
        print("  ERROR:", e)
    print()
    for m in res.mentions:
        flag = " ⚠" if m.needs_attention else ""
        sarc = " (sarcasm)" if m.is_sarcastic else ""
        print(f"[{m.id}] {m.polarity.value:8} {m.score:+.2f} {m.language:8}{sarc}{flag}  {m.english_gist}")

    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(res.model_dump_json(indent=2))
        print(f"\nSaved {a.out}")


if __name__ == "__main__":
    main()
