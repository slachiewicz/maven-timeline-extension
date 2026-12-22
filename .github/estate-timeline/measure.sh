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
# The project is changed in place (.mvn/extensions.xml, and pom.xml files that set <mavenOpts>
# for the invoker), so run it on a throwaway checkout.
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

mkdir -p "$project/.mvn"
extension="    <extension>
        <groupId>com.github.seregamorph</groupId>
        <artifactId>maven-timeline-extension</artifactId>
        <version>$version</version>
    </extension>"
# add the extension, or point an existing entry for it at this version
python3 -I - "$project/.mvn/extensions.xml" "$extension" <<'PY'
import re, sys
from pathlib import Path
path, extension = Path(sys.argv[1]), sys.argv[2]
text = path.read_text(encoding="utf-8") if path.is_file() else "<extensions>\n</extensions>\n"
entry = re.compile(r"[ \t]*<extension>(?:(?!</extension>).)*maven-timeline-extension.*?</extension>", re.S)
text = entry.sub(lambda _: extension, text, count=1) if entry.search(text) else text.replace("</extensions>", extension + "\n</extensions>", 1)
path.write_text(text, encoding="utf-8")
PY

timeline_opts="-DtimelineJsonReport=true -DtimelineDocker=false"
child_opts="-Dmaven.ext.class.path=$classpath $timeline_opts"

# A <mavenOpts> written in a POM wins over -Dinvoker.mavenOpts, so those get the options appended
python3 -I - "$project" <<'PY'
import re, sys
from pathlib import Path
project = Path(sys.argv[1])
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
    if changed != text:
        pom.write_text(changed, encoding="utf-8")
        print(f"timeline options added to mavenOpts in {pom.relative_to(project)}")
PY

rc=0
(cd "$project" && mvn -B -ntp \
    -Dmaven-invoker-plugin.version="$invoker_version" \
    -Dversion.maven-invoker-plugin="$invoker_version" \
    -Denforcer.skip \
    -DreportTestTimestamp=true \
    $timeline_opts \
    "-Dinvoker.mavenOpts=$child_opts" \
    "-Dtimeline.mavenOpts=$child_opts" \
    "$@") || rc=$?
exit $rc
