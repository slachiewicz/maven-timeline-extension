#!/usr/bin/env python3
"""Writes a Markdown summary of where the build time of a project went.

Usage: summary.py <project-dir> [title]

Reads the timeline extension's build-data.json of the build and of every integration-test build
forked by maven-invoker-plugin, the invoker's BUILD-*.xml job reports and the Surefire and
Failsafe TEST-*.xml reports. Files of nested test projects (anything below a second target
directory, or below target/it) count only as forked builds, never as reports of the project itself.
"""

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

TOP = 15


def seconds(value):
    return f"{value:.1f}" if value is not None else ""


def own_files(project, pattern):
    """Files of the project itself, not of the test projects it builds below target/it."""
    for path in sorted(project.glob(pattern)):
        parts = path.relative_to(project).parts
        if parts.count("target") > 1 or any(a == "target" and b == "it" for a, b in zip(parts, parts[1:])):
            continue
        yield path


def build_section(project):
    data_file = project / "target" / "timeline" / "build-data.json"
    if not data_file.is_file():
        return ["No timeline report: target/timeline/build-data.json is missing.", ""]
    data = json.loads(data_file.read_text(encoding="utf-8"))
    meta = data["meta"]
    lines = [
        f"Wall clock **{seconds(meta['duration'])} s**, sum of module times {seconds(meta['serialDuration'])} s, "
        f"{meta['modules']} modules, {meta['threads']} threads ({meta['builder']}).",
        "",
        "| Goal | Module | Exec s | Prepare s |",
        "|---|---|---:|---:|",
    ]
    goals = [
        (goal["execDur"], goal.get("prepareDur", 0.0), goal["name"], task["module"])
        for task in data["tasks"]
        for goal in task["goals"]
        if goal["name"] != "<prepare>"
    ]
    for exec_dur, prepare_dur, name, module in sorted(goals, reverse=True)[:TOP]:
        lines.append(f"| `{name}` | {module} | {seconds(exec_dur)} | {seconds(prepare_dur)} |")
    lines.append("")
    return lines


def child_session(build_log):
    """Session time of the forked build, read from its own timeline report (last invocation only)."""
    if not build_log:
        return None
    data_file = Path(build_log).parent / "target" / "timeline" / "build-data.json"
    if not data_file.is_file():
        return None
    return json.loads(data_file.read_text(encoding="utf-8"))["meta"]["duration"]


def invoker_section(project):
    jobs = []
    for report in own_files(project, "**/target/invoker-reports*/BUILD-*.xml"):
        attrs = ET.parse(report).getroot().attrib
        jobs.append(
            {
                "project": attrs.get("project", report.name),
                "result": attrs.get("result", ""),
                "time": float(attrs.get("time", 0)),
                "maven": float(attrs["mavenTime"]) if "mavenTime" in attrs else None,
                "pre": float(attrs.get("preBuildHookTime", 0)),
                "post": float(attrs.get("postBuildHookTime", 0)),
                "session": child_session(attrs.get("buildlog")),
            }
        )
    if not jobs:
        return []
    total = sum(job["time"] for job in jobs)
    lines = ["### Integration tests (maven-invoker-plugin)", ""]
    if all(job["maven"] is None for job in jobs):
        lines += [f"{len(jobs)} jobs, {seconds(total)} s in total. The invoker version in use does not record the time per stage.", ""]
    else:
        maven = sum(job["maven"] or 0 for job in jobs)
        pre = sum(job["pre"] for job in jobs)
        post = sum(job["post"] for job in jobs)
        with_session = [job for job in jobs if job["session"] is not None and job["maven"] is not None]
        lines += [
            f"{len(jobs)} jobs, {seconds(total)} s summed over all jobs (they may run in parallel).",
            "",
            "| Stage | Seconds | Share |",
            "|---|---:|---:|",
            f"| Maven processes | {seconds(maven)} | {maven / total:.0%} |",
            f"| Pre-build hooks | {seconds(pre)} | {pre / total:.0%} |",
            f"| Post-build hooks | {seconds(post)} | {post / total:.0%} |",
            f"| Other (selector, setup) | {seconds(total - maven - pre - post)} | {(total - maven - pre - post) / total:.0%} |",
            "",
        ]
        if with_session:
            maven_s = sum(job["maven"] for job in with_session)
            session_s = sum(job["session"] for job in with_session)
            lines += [
                f"For the {len(with_session)} jobs with a timeline report of their own, the forked Maven sessions took "
                f"{seconds(session_s)} s of {seconds(maven_s)} s in Maven processes; the remaining "
                f"{seconds(maven_s - session_s)} s ({(maven_s - session_s) / maven_s:.0%}) is JVM and Maven startup "
                "and shutdown. A job with several invocations reports the session of its last one.",
                "",
            ]
    lines += ["| Job | Result | Total s | Maven s | Session s | Pre s | Post s |", "|---|---|---:|---:|---:|---:|---:|"]
    for job in sorted(jobs, key=lambda job: job["time"], reverse=True)[:TOP]:
        lines.append(
            f"| {job['project']} | {job['result']} | {seconds(job['time'])} | {seconds(job['maven'])} "
            f"| {seconds(job['session'])} | {seconds(job['pre'])} | {seconds(job['post'])} |"
        )
    lines.append("")
    return lines


def tests_section(project):
    suites = []
    for report in own_files(project, "**/target/*-reports/TEST-*.xml"):
        if report.parent.name not in ("surefire-reports", "failsafe-reports"):
            continue
        root = ET.parse(report).getroot()
        suites.append((float(root.get("time", 0) or 0), int(root.get("tests", 0) or 0), root.get("name", report.stem), report.parent.name))
    if not suites:
        return []
    total = sum(suite[0] for suite in suites)
    lines = [
        "### Tests (Surefire and Failsafe)",
        "",
        f"{len(suites)} test classes, {sum(s[1] for s in suites)} tests, {seconds(total)} s summed over the classes.",
        "",
        "| Class | Tests | Seconds | Report |",
        "|---|---:|---:|---|",
    ]
    for time, tests, name, kind in sorted(suites, reverse=True)[:TOP]:
        lines.append(f"| `{name}` | {tests} | {seconds(time)} | {kind.split('-')[0]} |")
    lines.append("")
    return lines


def main():
    project = Path(sys.argv[1]).resolve()
    title = sys.argv[2] if len(sys.argv) > 2 else project.name
    lines = [f"## {title}", ""] + build_section(project) + invoker_section(project) + tests_section(project)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
