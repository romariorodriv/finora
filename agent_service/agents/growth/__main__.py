"""Local/operator-only CLI. Writes reports only to stdout."""
import argparse
import json
import sys
from .specialist import run

def main():
    parser = argparse.ArgumentParser(description="Sarela Growth Agent (read-only)")
    parser.add_argument("--days", type=int, default=28)
    parser.add_argument("--end", help="YYYY-MM-DD, Pacific Time")
    parser.add_argument("--ai", action="store_true", help="Send only aggregate metrics to configured model")
    args = parser.parse_args()
    try:
        report = run(args.days, args.end, use_ai=args.ai)
    except Exception as exc:
        # Do not print credentials or provider response bodies.
        print("Growth report failed: " + type(exc).__name__ + ". Check credentials, permissions and dates.", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
