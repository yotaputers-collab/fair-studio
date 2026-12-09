"""Run a scenario from JSON:  python -m fairstudio.cli examples/scn_01.json --dist uniform --seed 1"""
import argparse, json
from .engine import Control, Range3, Scenario, simulate


def load(path: str) -> Scenario:
    j = json.load(open(path))
    return Scenario(j["id"], j["name"], *(Range3(*j[k]) for k in ("tef", "vuln", "primary", "secondary")),
                    controls=tuple(Control(**c) for c in j.get("controls", [])))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("scenario"); p.add_argument("--n", type=int, default=10_000)
    p.add_argument("--seed", type=int); p.add_argument("--appetite", type=float, default=None)
    p.add_argument("--dist", choices=["uniform", "triangular", "pert"], default="triangular")
    a = p.parse_args()
    s = load(a.scenario)
    print(f"{s.id} {s.name}  ({a.dist}, n={a.n})")
    for case, r in simulate(s, a.n, a.seed, a.dist).items():
        x = r.summary(a.appetite)
        print(f"{case:9} mean {x['mean']/1e6:9.1f}M  p90 {x['p90']/1e6:9.1f}M  p95 {x['p95']/1e6:9.1f}M  max {x['max']/1e6:9.1f}M")


if __name__ == "__main__":
    main()
