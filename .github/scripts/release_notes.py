#!/usr/bin/env python3
"""Build GitHub Release notes for AgroSmart tags from CHANGELOG.md.

Every component has its own tag (``web-v5.67.1``, ``fw-v5.31.0``, ``repo-v1.9.0``...) and the
changelog has one section per release, sometimes shared by two components
(``## [fw 5.30.4 + web 5.65.0]``) or covering a range (``## [web 5.47.0 - 5.49.0]``). This script
finds the section of each tag, marks versions that a later section rolled back, and writes one
Markdown file per tag plus a ``plan.json`` that the release workflow follows.

Usage:
  release_notes.py plan --changelog CHANGELOG.md --repo OWNER/NAME --all-tags tags.txt \
      --out DIR [--latest auto|none] TAG [TAG ...]

It exits with code 1, and creates nothing, if any requested tag has no changelog section: a
release without notes is not published. Standard library only (runs on a bare CI runner).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field

COMPONENTS = {
    "repo": ("Repository", ("repo",), ".github/, docs/ and the published tests"),
    "cmd": ("Command function", ("cmd", "sendcommand"), "cloud/aws/lambdas/AgroSmart_V5_SendCommand/"),
    "fw": ("Station firmware", ("fw",), "firmware/station/"),
    "web": ("Web app", ("web",), "apps/web/"),
    "sched": ("Scheduler", ("sched", "scheduler"), "cloud/aws/lambdas/AgroSmart_Scheduler_Logic/"),
    "ack": ("Acknowledgement function", ("ack",), "cloud/aws/lambdas/AgroSmart_V5_AckToFirestore/"),
    "rules": ("Firestore rules", ("rules",), "cloud/firebase/firestore.rules"),
    "presence": ("Presence function", ("presence", "presencetofirestore"),
                 "cloud/aws/lambdas/AgroSmart_V5_PresenceToFirestore/"),
    # repo 1.16.12 (16/12/2026): tel-v was documented (CONTRIBUTING, versioning) but missing here, so
    # tel-v5.29.0 got "skip (not a release tag)" and no GitHub Release.
    "tel": ("Telemetry reading function", ("tel", "gettelemetry"), "cloud/aws/lambdas/AgroSmart_V5_GetTelemetry/"),
    # rollup 5.0.0 (18/12/2026, DATA-01): the function that keeps the 15-minute summaries of the telemetry.
    "rollup": ("Telemetry summary function", ("rollup", "telemetryrollup"),
               "cloud/aws/lambdas/AgroSmart_V5_TelemetryRollup/"),
    # auth 5.34.0 (25/12/2026): the API authorizer gets its own tag with its first scripted deploy.
    "auth": ("API authorizer", ("auth", "authorizer"), "cloud/aws/lambdas/AgroSmart_Firebase_Authorizer/"),
}
TAG_RE = re.compile(r"^(?P<comp>" + "|".join(COMPONENTS) + r")-v(?P<ver>\d+\.\d+\.\d+)$")
# Shaped like a component tag ("abc-v1.2.0") but with a prefix COMPONENTS does not know: an error, not a skip.
COMPONENT_LIKE_RE = re.compile(r"^[a-z]+-v\d+\.\d+\.\d+$")
# "web 5.66.0", "SendCommand 5.40.0", "web 5.47.0 – 5.49.0" (en dash or hyphen)
MENTION_RE = re.compile(r"([A-Za-z]+)\s+(\d+\.\d+\.\d+)(?:\s*[–-]\s*(\d+\.\d+\.\d+))?")


def vtuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


@dataclass
class Entry:
    heading: str                      # text after "## "
    body: str                         # section text without the heading line
    mentions: list[tuple[str, str, str]] = field(default_factory=list)  # (name, low, high)
    rolled_back: list[tuple[str, str, str]] = field(default_factory=list)

    @property
    def label(self) -> str:
        """Bracketed part of the heading: "[fw 5.30.4 + web 5.65.0]" -> "fw 5.30.4 + web 5.65.0"."""
        end = self.heading.rfind("]")
        return " / ".join(re.findall(r"\[([^\]]+)\]", self.heading[:end + 1]))

    @property
    def date(self) -> str:
        end = self.heading.rfind("]")
        return self.heading[end + 1:].strip().lstrip("\u2014").strip() if end >= 0 else ""


def mentions_in(text: str) -> list[tuple[str, str, str]]:
    return [(n.lower(), lo, hi or lo) for n, lo, hi in MENTION_RE.findall(text)]


def matches(mentions: list[tuple[str, str, str]], comp: str, ver: str) -> bool:
    aliases = COMPONENTS[comp][1]
    v = vtuple(ver)
    return any(n in aliases and vtuple(lo) <= v <= vtuple(hi) for n, lo, hi in mentions)


def parse_changelog(text: str) -> list[Entry]:
    entries: list[Entry] = []
    for chunk in re.split(r"(?m)^(?=## \[)", text)[1:]:
        heading, _, body = chunk.partition("\n")
        heading = heading[3:].strip()
        e = Entry(heading=heading, body=body.strip("\n"))
        e.mentions = mentions_in(e.label)
        for sec in re.findall(r"(?ms)^### Reverted\s*\n(.*?)(?=^### |\Z)", body):
            e.rolled_back.extend(mentions_in(sec))
        entries.append(e)
    return entries


def is_unreleased(e: Entry) -> bool:
    return "unreleased" in e.date.lower()


def lint(entries: list[Entry]) -> list[str]:
    """Mistakes a reader would notice in the changelog (DOC-CHLOG-02): a version that already shipped but still says
    "Unreleased", the same version in two sections, and a group title repeated inside one section (the usual trace
    of a merge that kept both sides). ``repo`` versions may ship without a tag of their own, so they are exempt
    from the first rule."""
    problems: list[str] = []
    shipped: dict[str, tuple[int, ...]] = {}
    for e in entries:
        if e.date and not is_unreleased(e):
            for name, _lo, hi in e.mentions:
                shipped[name] = max(shipped.get(name, (0,)), vtuple(hi))
    seen: dict[str, str] = {}
    for e in entries:
        if is_unreleased(e):
            for name, _lo, hi in e.mentions:
                if name != "repo" and vtuple(hi) < shipped.get(name, (0,)):
                    problems.append(f'[{e.label}] still says "Unreleased", but a newer {name} has already shipped')
        if e.label in seen:
            problems.append(f"[{e.label}] has two sections")
        seen[e.label] = e.heading
        groups = re.findall(r"(?m)^### (.+?)\s*$", e.body)
        problems += [f"[{e.label}] repeats the group '### {g}'" for g in sorted({g for g in groups if groups.count(g) > 1})]
    return problems


def find_entry(entries: list[Entry], comp: str, ver: str) -> Entry | None:
    for e in entries:  # newest first, as in the changelog
        if matches(e.mentions, comp, ver):
            return e
    return None


def rolled_back_by(entries: list[Entry], comp: str, ver: str, own: Entry) -> Entry | None:
    for e in entries:
        if e is not own and matches(e.rolled_back, comp, ver):
            return e
    return None


def previous_tag(tag: str, all_tags: list[str]) -> str | None:
    m = TAG_RE.match(tag)
    if not m:
        return None
    same = sorted((vtuple(t.group("ver")), t.string) for t in map(TAG_RE.match, all_tags)
                  if t and t.group("comp") == m.group("comp"))
    older = [name for v, name in same if v < vtuple(m.group("ver"))]
    return older[-1] if older else None


LINK_RE = re.compile(r"\]\((?!https?://|#|mailto:)([^)\s]+)\)")


def absolute_links(text: str, repo: str, ref: str) -> str:
    """Relative links in the changelog point at files of the repository; on a release page they
    would break, so they are pinned to the files as they were at this tag."""
    return LINK_RE.sub(lambda m: f"](https://github.com/{repo}/blob/{ref}/{m.group(1).lstrip('./')})", text)


def render(tag: str, entries: list[Entry], all_tags: list[str], repo: str) -> tuple[str, str]:
    m = TAG_RE.match(tag)
    if not m:
        raise ValueError(f"not a release tag: {tag}")
    comp, ver = m.group("comp"), m.group("ver")
    name, _, path = COMPONENTS[comp]
    entry = find_entry(entries, comp, ver)
    if entry is None:
        raise LookupError(tag)
    lines: list[str] = []
    later = rolled_back_by(entries, comp, ver, entry)
    if later is not None:
        lines += [f"> **Rolled back** in {later.label}. Kept for the record; "
                  "it is not the version in production.", ""]
    if len(entry.mentions) > 1:
        lines += [f"_Released together: {entry.label}._", ""]
    lines += [absolute_links(entry.body.strip(), repo, tag), "", "---", ""]
    lines.append(f"- **Component:** {name} (`{path}`)" + (f" · released {entry.date}" if entry.date else ""))
    prev = previous_tag(tag, all_tags)
    if prev:
        lines.append(f"- **Changes since {prev}:** https://github.com/{repo}/compare/{prev}...{tag}")
    archive = f"agrosmart-iot-{tag}.tar.gz"
    lines.append(f"- **Source archive:** `{archive}`, the whole repository at this tag, with a signed "
                 f"build provenance (Sigstore). Verify it with "
                 f"`gh attestation verify {archive} -R {repo}`")
    lines.append(f"- **Full history:** [CHANGELOG.md](https://github.com/{repo}/blob/main/CHANGELOG.md)")
    return f"{name} {ver}", "\n".join(lines) + "\n"


def plan(args: argparse.Namespace) -> int:
    with open(args.changelog, encoding="utf-8") as fh:
        entries = parse_changelog(fh.read())
    with open(args.all_tags, encoding="utf-8") as fh:
        all_tags = [t.strip() for t in fh if TAG_RE.match(t.strip())]
    tags = [t for t in args.tags if TAG_RE.match(t)]
    unknown = sorted(t for t in args.tags if not TAG_RE.match(t) and COMPONENT_LIKE_RE.match(t))
    skipped = sorted(set(args.tags) - set(tags) - set(unknown))
    missing, items = [], []
    newest_repo = max((t for t in all_tags if t.startswith("repo-v")),
                      key=lambda t: vtuple(t[6:]), default=None)
    for tag in tags:
        try:
            title, notes = render(tag, entries, all_tags, args.repo)
        except LookupError:
            missing.append(tag)
            continue
        entry = find_entry(entries, *TAG_RE.match(tag).groups())
        if entry is not None and is_unreleased(entry):
            # A warning and not an error: the tag is already public, and a missing release page would be worse.
            print(f'::warning::{tag} is published, but its changelog section still says "Unreleased"')
        latest = args.latest == "auto" and tag == newest_repo
        items.append({"tag": tag, "title": title, "latest": latest, "notes": f"{tag}.md"})
        os.makedirs(args.out, exist_ok=True)
        with open(os.path.join(args.out, f"{tag}.md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(notes)
    for t in skipped:
        print(f"skip (not a release tag): {t}")
    for t in missing:
        print(f"MISSING changelog section for {t}")
    for t in unknown:
        print(f"UNKNOWN component prefix in {t} (add it to COMPONENTS and to the tags of release.yml)")
    if missing or unknown:
        return 1
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "plan.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(items, fh, indent=1)
    print(f"planned {len(items)} release(s)")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--changelog", required=True)
    p.add_argument("--repo", required=True)
    p.add_argument("--all-tags", required=True, help="file with every tag of the repository, one per line")
    p.add_argument("--out", required=True)
    p.add_argument("--latest", choices=("auto", "none"), default="auto",
                   help="auto: mark the newest repo-v tag as the latest release")
    p.add_argument("tags", nargs="+")
    return plan(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
