"""run.py <maven-invoker-plugin checkout> <runner-number> <out.csv>

Times `mvn verify` with the ITs for each variant on one runner, in an order rotated by runner
number, after one unmeasured warm-up build that fills the local repository.
"""
import csv, glob, subprocess, sys, time, xml.etree.ElementTree as ET
from pathlib import Path

project, runner, out = Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])
FLAGS = "-XX:TieredStopAtLevel=1 -XX:+UseSerialGC "
ARMS = {"base": ("", "1"), "flags": (FLAGS, "1"), "flags-0.75C": (FLAGS, "0.75C"), "flags-1C": (FLAGS, "1C")}
pom = project / "pom.xml"
original = pom.read_text(encoding="utf-8")


def build(flags, threads, log):
    text = original.replace("<mavenOpts>-Djava.io.tmpdir", f"<mavenOpts>{flags}-Djava.io.tmpdir")
    assert not flags or text.count(flags) == 2, "expected two mavenOpts entries"
    pom.write_text(text, encoding="utf-8")
    start = time.monotonic()
    with open(log, "w") as f:
        rc = subprocess.call(
            ["mvn", "-B", "-ntp", "-Prun-its", "clean", "verify", f"-Dinvoker.parallelThreads={threads}",
             "-Dinvoker.rerunFailingTestsCount=0"], cwd=project, stdout=f, stderr=subprocess.STDOUT)
    return rc, time.monotonic() - start


rc, wall = build("", "1", f"warmup-{runner}.log")
print(f"warm-up rc={rc} {wall:.0f}s", flush=True)
names = list(ARMS)
shift = (runner - 1) % len(names)
with open(out, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["runner", "position", "arm", "rc", "wall_s", "jobs", "job_s", "failed"])
    for position, arm in enumerate(names[shift:] + names[:shift], 1):
        rc, wall = build(*ARMS[arm], f"{arm}-{runner}.log")
        jobs = [ET.parse(p).getroot().attrib for p in glob.glob(str(project / "target/invoker-reports*/BUILD-*.xml"))]
        failed = sum(j.get("result", "").startswith(("failure", "error")) for j in jobs)
        row = [runner, position, arm, rc, round(wall, 1), len(jobs), round(sum(float(j.get("time", 0)) for j in jobs), 1), failed]
        w.writerow(row)
        f.flush()
        print(row, flush=True)
