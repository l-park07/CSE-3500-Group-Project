"""Demo: run the NRMP matching algorithm in algo.py on the seed7 CT simulation data.

algo.py is a script (its matching loop runs at import time on module-level lists)
and loads the seed7 CSVs into Program / Applicant objects in between.

Usage:  python3 demo.py [data_dir]      (default: current directory)
"""
import csv
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = sys.argv[1] if len(sys.argv) > 1 else HERE
sys.path.insert(0, HERE)
import ct_codes  # noqa: E402  (hospital / specialty lookup tables)


# ---------------------------------------------------------------- run algo.py
def run_algo(programs_csv, applicants_csv, algo_path):
    src = open(algo_path, encoding="utf-8").read().splitlines(keepends=True)
    start = next(i for i, l in enumerate(src) if l.startswith("Applicants = []"))
    end = next(i for i, l in enumerate(src) if l.startswith("ApplicantID = {}"))
    head, tail = "".join(src[:start]), "".join(src[end + 1:])

    ns = {"__name__": "algo_demo"}
    exec(compile(head, algo_path, "exec"), ns)            # defs + classes only

    Program, Applicant = ns["Program"], ns["Applicant"]
    split = lambda s: [int(x) for x in s.split(";")] if s else []

    prog_rows = list(csv.DictReader(open(programs_csv, encoding="utf-8")))
    app_rows = list(csv.DictReader(open(applicants_csv, encoding="utf-8")))

    # algo assigns ids 1..N in creation order, so rows must be created in id order
    prog_rows.sort(key=lambda r: int(r["program_id"]))
    app_rows.sort(key=lambda r: int(r["applicant_id"]))
    Programs, Applicants = [], []
    for r in prog_rows:
        p = Program(int(r["quota"]), code=int(r["code"]), rol=split(r["rol"]))
        assert p.id == int(r["program_id"])
        p.hospital = ct_codes.hospital_of(p.code)           # decode with ct_codes
        p.specialty = ct_codes.specialty_of(p.code)
        assert (p.hospital, p.specialty) == (r["hospital"], r["specialty"]), p.code
        Programs.append(p)
    for r in app_rows:
        a = Applicant(rol=split(r["rol"]), couple=int(r["couple_id"]))
        assert a.id == int(r["applicant_id"])
        Applicants.append(a)

    ns.update(Programs=Programs, Applicants=Applicants,
              ProgramID={p.id: p for p in Programs},
              ApplicantID={a.id: a for a in Applicants},
              Tent=[], Confirmed=[], Unmatched=[])
    exec(compile(tail, algo_path, "exec"), ns)               # queue + matching loop
    return ns


# ------------------------------------------------------------------- checks
def check_results(ns):
    Programs, Applicants = ns["Programs"], ns["Applicants"]
    Confirmed, Unmatched, Tent = ns["Confirmed"], ns["Unmatched"], ns["Tent"]
    PID = ns["ProgramID"]
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"  [{'PASS' if cond else 'FAIL'}] {label}")

    check("Tent and queue are empty at the end", not Tent and ns["queue"].size() == 0)
    check("every applicant is in exactly one of Confirmed / Unmatched",
          sorted(a.id for a in Confirmed + Unmatched) == [a.id for a in Applicants])
    check("no program exceeds its quota",
          all(len(p.match) <= p.quota for p in Programs))
    check("applicant.match agrees with program.match",
          all((a.match is None) == (a in Unmatched) and
              (a.match is None or a in a.match.match) for a in Applicants))
    check("every match is mutually ranked",
          all(a.match is None or (a.match.id in a.rol and a.id in a.match.rol)
              for a in Applicants))

    # stability: no (applicant, program) pair that would both rather be matched
    blocking = []
    for a in Applicants:
        for pid in a.rol:
            if a.match is not None and pid == a.match.id:
                break                                    # only programs a prefers
            p = PID[pid]
            if a.id not in p.rol:
                continue
            if len(p.match) < p.quota:
                blocking.append((a.id, pid))
            elif any(p.rol.index(a.id) < p.rol.index(m.id) for m in p.match):
                blocking.append((a.id, pid))
    check(f"stable: no blocking pairs (found {len(blocking)})", not blocking)
    return ok


def reference_da(Programs, Applicants):
    """Independent applicant-proposing deferred acceptance, for cross-checking."""
    prank = {p.id: {aid: i for i, aid in enumerate(p.rol)} for p in Programs}
    quota = {p.id: p.quota for p in Programs}
    held = {p.id: [] for p in Programs}
    nxt = {a.id: 0 for a in Applicants}
    rol = {a.id: a.rol for a in Applicants}
    free = [a.id for a in Applicants]
    while free:
        aid = free.pop()
        while nxt[aid] < len(rol[aid]):
            pid = rol[aid][nxt[aid]]
            nxt[aid] += 1
            if aid not in prank[pid]:
                continue
            held[pid].append(aid)
            if len(held[pid]) <= quota[pid]:
                break                                   # held, nobody bumped
            held[pid].sort(key=lambda x: prank[pid][x])
            bumped = held[pid].pop()                    # bump the worst
            if bumped != aid:
                free.append(bumped)                     # someone else is bumped
                break                                   # aid is held; done
            # aid itself was bumped: keep proposing down its list
    return {aid: pid for pid, l in held.items() for aid in l}


# ------------------------------------------------------------------- report
def report(ns):
    Programs, Applicants = ns["Programs"], ns["Applicants"]
    Confirmed, Unmatched = ns["Confirmed"], ns["Unmatched"]
    n, m = len(Applicants), len(Confirmed)
    seats = sum(p.quota for p in Programs)

    print(f"\nApplicants: {n}   Programs: {len(Programs)}   Total seats: {seats}")
    print(f"Matched: {m} ({m / n:.1%})   Unmatched: {len(Unmatched)} ({len(Unmatched) / n:.1%})")
    print(f"Seats filled: {m}/{seats} ({m / seats:.1%})   Unfilled seats: {seats - m}")

    print("\nWhere matched applicants landed, by position on their own rank list:")
    dist = Counter(a.rol.index(a.match.id) + 1 for a in Confirmed)
    for k in sorted(dist):
        print(f"  choice #{k:<2d} {dist[k]:4d}  {dist[k] / m:6.1%}  {'#' * round(40 * dist[k] / m)}")
    print(f"  avg rank of matched choice: {sum(k * v for k, v in dist.items()) / m:.2f}")

    print("\nProgram results (sorted by specialty, then hospital):")
    print(f"  {'Specialty':<34}{'Hospital':<42}{'Filled':>8}{'Worst rank':>12}")
    for p in sorted(Programs, key=lambda p: (p.specialty, p.hospital)):
        worst = max((p.rol.index(a.id) + 1 for a in p.match), default=0)
        flag = "" if len(p.match) == p.quota else "  <- unfilled"
        print(f"  {p.specialty[:33]:<34}{p.hospital[:41]:<42}"
              f"{len(p.match):>4}/{p.quota:<3}{worst or '-':>11}{flag}")

    print("\nBy specialty:")
    by = {}
    for p in Programs:
        s = by.setdefault(p.specialty, [0, 0, 0])
        s[0] += p.quota; s[1] += len(p.match)
    for p in Programs:
        pass
    apps_to = Counter()
    for a in Applicants:
        if a.rol:
            apps_to[ns["ProgramID"][a.rol[0]].specialty] += 1
    print(f"  {'Specialty':<34}{'Seats':>6}{'Filled':>8}{'Applicants (1st choice)':>26}")
    for s, (q, f, _) in sorted(by.items(), key=lambda kv: -kv[1][0]):
        print(f"  {s:<34}{q:>6}{f:>8}{apps_to[s]:>26}")

    print("\nUnmatched applicants:")
    um = Counter(ns["ProgramID"][a.rol[0]].specialty for a in Unmatched)
    for s, c in um.most_common():
        print(f"  {s:<34}{c:>4}  (by first-choice specialty)")
    ex = Unmatched[:5]
    for a in ex:
        print(f"  e.g. applicant {a.id}: ranked {a.rol}")


def main():
    ns = run_algo(os.path.join(DATA, "sim_seed7_programs.csv"),
                  os.path.join(DATA, "sim_seed7_applicants.csv"),
                  os.path.join(HERE, "algo.py"))
    print("=" * 78 + "\nNRMP MATCH DEMO  --  CT categorical residencies\n" + "=" * 78)
    report(ns)

    print("\n" + "=" * 78 + "\nVERIFICATION\n" + "=" * 78)
    ok = check_results(ns)
    ref = reference_da(ns["Programs"], ns["Applicants"])
    mine = {a.id: a.match.id for a in ns["Applicants"] if a.match}
    same = ref == mine
    print(f"  [{'PASS' if same else 'FAIL'}] identical to independent deferred-acceptance "
          f"result ({len(mine)} vs {len(ref)} matches)")
    if not same:
        diff = [k for k in set(ref) | set(mine) if ref.get(k) != mine.get(k)]
        print(f"        {len(diff)} applicants differ, e.g. {diff[:5]}")
    print("\nOVERALL:", "ALL CHECKS PASSED" if ok and same else "SOME CHECKS FAILED")


if __name__ == "__main__":
    main()
