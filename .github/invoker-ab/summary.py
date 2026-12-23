"""summary.py <dir-with-csv>: per-arm times, and each arm relative to base on the same runner."""
import csv, glob, statistics, sys

rows = [r for p in glob.glob(f"{sys.argv[1]}/**/*.csv", recursive=True) for r in csv.DictReader(open(p))]
ok = {(r["runner"], r["arm"]): r for r in rows if r["rc"] == "0"}
print("| Variant | Runs passed | Median wall s | Median ratio to base on the same runner | Range | Median summed job s |")
print("|---|---:|---:|---:|---|---:|")
for arm in ("base", "flags", "flags-0.75C", "flags-1C"):
    mine = [r for (_, a), r in ok.items() if a == arm]
    ratios = [float(r["wall_s"]) / float(ok[(n, "base")]["wall_s"]) for (n, a), r in ok.items() if a == arm and (n, "base") in ok]
    total = sum(r["arm"] == arm for r in rows)
    if not mine:
        print(f"| {arm} | 0/{total} | | | | |")
        continue
    ratio = f"{statistics.median(ratios):.2f} | {min(ratios):.2f} to {max(ratios):.2f}" if ratios else " | "
    print(f"| {arm} | {len(mine)}/{total} | {statistics.median(float(r['wall_s']) for r in mine):.0f} | {ratio} | "
          f"{statistics.median(float(r['job_s']) for r in mine):.0f} |")
