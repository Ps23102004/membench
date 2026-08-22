import argparse
import json
import sys
from pathlib import Path

from membench.backends.embed_backend import EmbedBackend
from membench.backends.grep_backend import GrepBackend
from membench.backends.recency_backend import RecencyBackend
from membench.metrics import aggregate
from membench.ollama import OllamaUnavailable
from membench.runner import run_probe_records
from membench.scenario import load_all_scenarios, validate_scenario

BACKENDS = {"grep": GrepBackend, "embed": EmbedBackend, "recency": RecencyBackend}
REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SCENARIOS_DIR = REPO_ROOT / "scenarios"
COLUMNS = [
    "recall@k", "precision@k", "staleness@1", "leak_rate@k",
    "abstention_rate", "contradiction_resolution", "tokens_per_query",
]


def _fmt(v) -> str:
    if v is None:
        return "n/a"
    return f"{v:.3f}"


def _print_table(rows: list[list], headers: list[str]) -> None:
    widths = [max(len(str(h)), *(len(str(r[i])) for r in rows)) if rows else len(str(h))
              for i, h in enumerate(headers)]

    def fmt_row(cells):
        return "  ".join(str(c).ljust(w) for c, w in zip(cells, widths))

    print(fmt_row(headers))
    print(fmt_row(["-" * w for w in widths]))
    for r in rows:
        print(fmt_row(r))


def _score(backend_cls, scenarios: dict, k: int):
    """Run one backend over every given scenario. Returns (scorecard, error_or_None)."""
    backend = backend_cls()
    try:
        records = []
        for scenario in scenarios.values():
            records.extend(run_probe_records(backend, scenario, k))
        return aggregate(records), None
    except OllamaUnavailable as e:
        return None, str(e)


def cmd_run(args) -> int:
    scenarios = load_all_scenarios(args.scenarios_dir, suite=args.suite)
    if not scenarios:
        print(f"No scenarios found for suite={args.suite!r} in {args.scenarios_dir}", file=sys.stderr)
        return 1

    result, err = _score(BACKENDS[args.backend], scenarios, args.k)
    if err:
        print(f"[skip] {args.backend}: {err}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps({"backend": args.backend, **result}, indent=2))
    else:
        rows = [[args.backend, result["n_probes"]] + [_fmt(result[c]) for c in COLUMNS]]
        _print_table(rows, ["backend", "n_probes"] + COLUMNS)
    return 0


def cmd_leaderboard(args) -> int:
    scenarios = load_all_scenarios(args.scenarios_dir)
    results, skipped = {}, []
    for name, cls in BACKENDS.items():
        result, err = _score(cls, scenarios, args.k)
        if err:
            skipped.append((name, err))
        else:
            results[name] = result

    # Sort by recall descending, NOT by staleness@1 ascending: a backend that
    # returns nothing scores a perfect (undefined -> best-case) staleness@1
    # and 0 recall, so ranking by staleness alone lets silence win. Recall is
    # exactly what an empty/near-empty backend can't fake.
    ranked = sorted(results.items(), key=lambda kv: -(kv[1]["recall@k"] or 0.0))

    if args.json:
        print(json.dumps(dict(ranked), indent=2))
    else:
        rows = [[name] + [_fmt(r[c]) for c in COLUMNS] for name, r in ranked]
        _print_table(rows, ["backend"] + COLUMNS)
        if ranked:
            n_suites = len(scenarios)
            n_probes = ranked[0][1]["n_probes"]
            print(f"\nAcross {n_suites} suites and {n_probes} probes (sorted by recall@k, descending):")
            for name, r in ranked:
                if r["staleness@1"] is None:
                    stale_str = "n/a"
                else:
                    lo, hi = r["staleness@1_ci95"]
                    stale_str = f"{r['staleness@1']:.0%} staleness@1 (95% CI {lo:.0%}-{hi:.0%})"
                abst = r["abstention_rate"]
                abst_note = f", {abst:.0%} abstained" if abst else ""
                print(f"  {name}: {r['recall@k']:.0%} recall / {stale_str}{abst_note}")

    for name, err in skipped:
        print(f"[skip] {name}: {err}", file=sys.stderr)
    return 0


def cmd_validate(args) -> int:
    path = Path(args.path)
    files = sorted(path.glob("*.json")) if path.is_dir() else [path]
    if not files:
        print(f"No scenario files found at {path}", file=sys.stderr)
        return 1

    seen_ids: set = set()
    total_errors = 0
    for f in files:
        scenario = json.loads(f.read_text())
        errors = validate_scenario(scenario, seen_ids)
        if errors:
            total_errors += len(errors)
            print(f"{f.name}: {len(errors)} problem(s)")
            for e in errors:
                print(f"  - {e}")
        else:
            print(f"{f.name}: OK")
    return 1 if total_errors else 0


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="membench")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="run one backend over one or all suites")
    p_run.add_argument("--backend", required=True, choices=sorted(BACKENDS))
    p_run.add_argument("--suite", default=None)
    p_run.add_argument("--json", action="store_true")
    p_run.add_argument("--k", type=int, default=5)
    p_run.add_argument("--scenarios-dir", default=str(DEFAULT_SCENARIOS_DIR))
    p_run.set_defaults(func=cmd_run)

    p_lb = sub.add_parser("leaderboard", help="run all shipped backends over all suites")
    p_lb.add_argument("--json", action="store_true")
    p_lb.add_argument("--k", type=int, default=5)
    p_lb.add_argument("--scenarios-dir", default=str(DEFAULT_SCENARIOS_DIR))
    p_lb.set_defaults(func=cmd_leaderboard)

    p_val = sub.add_parser("validate", help="lint scenario files")
    p_val.add_argument("path", nargs="?", default=str(DEFAULT_SCENARIOS_DIR))
    p_val.set_defaults(func=cmd_validate)

    args = parser.parse_args(argv)
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
