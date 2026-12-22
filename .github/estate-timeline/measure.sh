#!/usr/bin/env bash
#
# Builds a Maven project with the timeline extension of this checkout, also loaded into the
# Maven builds that maven-invoker-plugin forks for integration tests, and with test timestamps in
# the Surefire reports. Usage: measure.sh <project-dir> [maven arguments...]
#
# The extension must be installed first (./mvnw install -DskipTests). INVOKER_VERSION selects the
# maven-invoker-plugin version (default 3.11.0-SNAPSHOT, which records the time per stage of every
# integration test); MAVEN_REPO is the local repository (default ~/.m2/repository).
#
# The extension is passed on the command line, not registered in .mvn/extensions.xml: builds that
# tests start below the project would find that file and fail to resolve the extension. pom.xml
# files that set <mavenOpts> or a literal version for the invoker are changed in place, so use a
# throwaway checkout.
set -euo pipefail

project=$(cd "$1" && pwd)
shift
root=$(cd "$(dirname "$0")/../.." && pwd)
repo=${MAVEN_REPO:-$HOME/.m2/repository}
invoker_version=${INVOKER_VERSION:-3.11.0-SNAPSHOT}

version=$(sed -n '/<artifactId>maven-timeline-extension<\/artifactId>/{n;s:.*<version>\(.*\)</version>.*:\1:p;}' "$root/pom.xml")
jar="$repo/com/github/seregamorph/maven-timeline-extension/$version/maven-timeline-extension-$version.jar"
[[ -f "$jar" ]] || { echo "Extension $version is not installed: $jar" >&2; exit 2; }

deps=$(mktemp)
(cd "$root" && ./mvnw -B -q -ntp dependency:build-classpath -DincludeScope=runtime -Dmdep.outputFile="$deps")
classpath="$jar:$(cat "$deps")"

timeline_opts="-DtimelineJsonReport=true -DtimelineDocker=false"
child_opts="-Dmaven.ext.class.path=$classpath $timeline_opts"

# A <mavenOpts> written in a POM wins over -Dinvoker.mavenOpts, so those get the options appended.
# A literal invoker <version> wins over the version properties, so it is replaced.
python3 -I - "$project" "$invoker_version" <<'PY'
import re, sys
from pathlib import Path
project, invoker_version = Path(sys.argv[1]), sys.argv[2]
for pom in project.rglob("pom.xml"):
    parts = pom.relative_to(project).parts
    if "src" in parts or "target" in parts:
        continue
    text = pom.read_text(encoding="utf-8")
    changed = re.sub(
        r"<mavenOpts>((?:(?!invoker\.mavenOpts|timeline\.mavenOpts)[^<])*)</mavenOpts>",
        r"<mavenOpts>\1 ${timeline.mavenOpts}</mavenOpts>",
        text,
    )
    changed = re.sub(
        r"(<artifactId>maven-invoker-plugin</artifactId>\s*<version>)[^<$]+(</version>)",
        lambda match: match[1] + invoker_version + match[2],
        changed,
    )
    if changed != text:
        pom.write_text(changed, encoding="utf-8")
        print(f"changed invoker settings in {pom.relative_to(project)}")
PY

rc=0
(cd "$project" && mvn -B -ntp \
    -Dmaven-invoker-plugin.version="$invoker_version" \
    -Dversion.maven-invoker-plugin="$invoker_version" \
    -Denforcer.skip \
    -DreportTestTimestamp=true \
    "-Dmaven.ext.class.path=$classpath" \
    $timeline_opts \
    "-Dinvoker.mavenOpts=$child_opts" \
    "-Dtimeline.mavenOpts=$child_opts" \
    "$@") || rc=$?
exit $rc
