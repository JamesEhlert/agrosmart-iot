"""Tests for release_notes.py (run: python -m unittest discover -s .github/scripts)."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import release_notes as rn  # noqa: E402

REPO = "owner/agrosmart-iot"
CHANGELOG = """# Changelog

## [repo 1.9.0] — 2026-12-10

### Added
- Releases. See [ADR 0005](docs/adr/0005-x.md) and [site](https://example.com) and [top](#top).

## [web 5.66.1] — 2026-12-08

### Reverted
- The guest projection (web 5.66.0, ack 5.35.0, scheduler 5.31.0) was rolled back.

## [Guest history — web 5.66.0, rules 5.33.0, ack 5.35.0, scheduler 5.31.0] — 2026-12-08

### Security
- Guest projection.

## [SendCommand 5.40.0] — 2026-12-08

- Rate limits.

## [fw 5.30.4 + web 5.65.0] — 2026-12-07

- Button.

## [web 5.51.0] / [sched 5.29.0] — 2026-12-01

- Time zones.

## [web 5.47.0 – 5.49.0] — 2026-11-26 to 2026-11-28

- **5.48.x**: mobile.
"""
TAGS = ["repo-v1.8.0", "repo-v1.9.0", "web-v5.48.0", "web-v5.48.1", "web-v5.51.0", "web-v5.65.0",
        "web-v5.66.0", "web-v5.66.1", "fw-v5.30.4", "cmd-v5.40.0", "sched-v5.29.0", "ponto-restauracao-20261129"]


class ReleaseNotesTest(unittest.TestCase):
    def setUp(self):
        self.entries = rn.parse_changelog(CHANGELOG)

    def notes(self, tag):
        return rn.render(tag, self.entries, TAGS, REPO)

    def test_plain_entry_title_and_component(self):
        title, body = self.notes("repo-v1.9.0")
        self.assertEqual(title, "Repository 1.9.0")
        self.assertIn("released 2026-12-10", body)
        self.assertIn("compare/repo-v1.8.0...repo-v1.9.0", body)

    def test_relative_links_pinned_to_the_tag(self):
        _, body = self.notes("repo-v1.9.0")
        self.assertIn(f"](https://github.com/{REPO}/blob/repo-v1.9.0/docs/adr/0005-x.md)", body)
        self.assertIn("](https://example.com)", body)
        self.assertIn("](#top)", body)

    def test_alias_and_shared_entry(self):
        self.assertEqual(self.notes("cmd-v5.40.0")[0], "Command function 5.40.0")
        _, fw = self.notes("fw-v5.30.4")
        _, web = self.notes("web-v5.65.0")
        self.assertIn("Released together: fw 5.30.4 + web 5.65.0", fw)
        self.assertIn("- Button.", web)

    def test_two_bracket_heading(self):
        self.assertIn("Time zones", self.notes("sched-v5.29.0")[1])
        self.assertIn("Time zones", self.notes("web-v5.51.0")[1])

    def test_range_heading(self):
        self.assertIn("5.48.x", self.notes("web-v5.48.1")[1])
        self.assertIn("compare/web-v5.48.0...web-v5.48.1", self.notes("web-v5.48.1")[1])

    def test_rolled_back_version_is_flagged_and_its_fix_is_not(self):
        self.assertIn("**Rolled back** in web 5.66.1", self.notes("web-v5.66.0")[1])
        self.assertNotIn("Rolled back", self.notes("web-v5.66.1")[1])

    def test_dash_inside_brackets_does_not_cut_the_heading(self):
        self.assertIn("Guest projection", self.notes("web-v5.66.0")[1])

    def test_missing_entry_raises(self):
        with self.assertRaises(LookupError):
            rn.render("fw-v9.9.9", self.entries, TAGS, REPO)

    def test_plan_marks_only_newest_repo_tag_latest_and_skips_restore_tags(self):
        with tempfile.TemporaryDirectory() as d:
            cl, tl, out = os.path.join(d, "CHANGELOG.md"), os.path.join(d, "tags.txt"), os.path.join(d, "o")
            open(cl, "w", encoding="utf-8").write(CHANGELOG)
            open(tl, "w", encoding="utf-8").write("\n".join(TAGS))
            rc = rn.main(["plan", "--changelog", cl, "--repo", REPO, "--all-tags", tl, "--out", out,
                          "repo-v1.9.0", "web-v5.66.0", "ponto-restauracao-20261129"])
            self.assertEqual(rc, 0)
            plan = json.load(open(os.path.join(out, "plan.json"), encoding="utf-8"))
            self.assertEqual([p["tag"] for p in plan], ["repo-v1.9.0", "web-v5.66.0"])
            self.assertEqual([p["latest"] for p in plan], [True, False])
            self.assertTrue(os.path.exists(os.path.join(out, "web-v5.66.0.md")))

    def test_plan_fails_and_writes_no_plan_when_a_tag_has_no_entry(self):
        with tempfile.TemporaryDirectory() as d:
            cl, tl, out = os.path.join(d, "CHANGELOG.md"), os.path.join(d, "tags.txt"), os.path.join(d, "o")
            open(cl, "w", encoding="utf-8").write(CHANGELOG)
            open(tl, "w", encoding="utf-8").write("\n".join(TAGS + ["fw-v9.9.9"]))
            rc = rn.main(["plan", "--changelog", cl, "--repo", REPO, "--all-tags", tl, "--out", out,
                          "repo-v1.9.0", "fw-v9.9.9"])
            self.assertEqual(rc, 1)
            self.assertFalse(os.path.exists(os.path.join(out, "plan.json")))

    def test_latest_none(self):
        with tempfile.TemporaryDirectory() as d:
            cl, tl, out = os.path.join(d, "CHANGELOG.md"), os.path.join(d, "tags.txt"), os.path.join(d, "o")
            open(cl, "w", encoding="utf-8").write(CHANGELOG)
            open(tl, "w", encoding="utf-8").write("\n".join(TAGS))
            rn.main(["plan", "--changelog", cl, "--repo", REPO, "--all-tags", tl, "--out", out,
                     "--latest", "none", "repo-v1.9.0"])
            self.assertFalse(json.load(open(os.path.join(out, "plan.json"), encoding="utf-8"))[0]["latest"])

    def test_unknown_component_prefix_fails_instead_of_skipping(self):
        with tempfile.TemporaryDirectory() as d:
            cl, tl, out = os.path.join(d, "CHANGELOG.md"), os.path.join(d, "tags.txt"), os.path.join(d, "o")
            open(cl, "w", encoding="utf-8").write(CHANGELOG)
            open(tl, "w", encoding="utf-8").write("\n".join(TAGS + ["xyz-v1.0.0"]))
            rc = rn.main(["plan", "--changelog", cl, "--repo", REPO, "--all-tags", tl, "--out", out,
                          "repo-v1.9.0", "xyz-v1.0.0", "ponto-restauracao-20261129"])
            self.assertEqual(rc, 1)
            self.assertFalse(os.path.exists(os.path.join(out, "plan.json")))

    def test_shared_cmd_and_tel_section_gives_two_releases(self):
        """repo 1.16.12: tel-v5.29.0 was skipped as "not a release tag" (tel missing from COMPONENTS)."""
        path = os.path.join(os.path.dirname(__file__), "..", "..", "CHANGELOG.md")
        with tempfile.TemporaryDirectory() as d:
            tl, out = os.path.join(d, "tags.txt"), os.path.join(d, "o")
            open(tl, "w", encoding="utf-8").write("cmd-v5.45.0\ntel-v5.29.0\n")
            rc = rn.main(["plan", "--changelog", path, "--repo", REPO, "--all-tags", tl, "--out", out,
                          "cmd-v5.45.0", "tel-v5.29.0"])
            self.assertEqual(rc, 0)
            plan = json.load(open(os.path.join(out, "plan.json"), encoding="utf-8"))
            self.assertEqual([p["title"] for p in plan],
                             ["Command function 5.45.0", "Telemetry reading function 5.29.0"])

    def test_release_workflow_triggers_on_every_component(self):
        """The tag filter of release.yml and COMPONENTS must list the same prefixes."""
        import re
        path = os.path.join(os.path.dirname(__file__), "..", "workflows", "release.yml")
        with open(path, encoding="utf-8") as fh:
            line = next(l for l in fh if l.strip().startswith("tags:"))
        prefixes = set(re.findall(r'"([a-z]+)-v\*"', line))
        self.assertEqual(prefixes, set(rn.COMPONENTS))

    def test_real_changelog_covers_every_heading_format(self):
        """Every section of the real CHANGELOG.md names at least one component and version."""
        path = os.path.join(os.path.dirname(__file__), "..", "..", "CHANGELOG.md")
        with open(path, encoding="utf-8") as fh:
            entries = rn.parse_changelog(fh.read())
        self.assertGreater(len(entries), 40)
        for e in entries:
            self.assertTrue(e.mentions, f"section without component/version: {e.heading}")

    def test_real_changelog_has_no_stale_or_repeated_section(self):
        """DOC-CHLOG-02: runs on every pull request, before the tag exists."""
        path = os.path.join(os.path.dirname(__file__), "..", "..", "CHANGELOG.md")
        with open(path, encoding="utf-8") as fh:
            self.assertEqual(rn.lint(rn.parse_changelog(fh.read())), [])

    def test_lint_finds_each_mistake(self):
        text = ("## [web 5.2.0] \u2014 2026-12-10\n\n### Added\n- a\n\n### Added\n- b\n\n"
                "## [web 5.1.0] \u2014 Unreleased\n\n### Fixed\n- c\n\n"
                "## [fw 5.9.0] \u2014 Unreleased\n\n- next one, fine\n\n"
                "## [repo 1.0.1] \u2014 Unreleased\n\n- ships with the others, fine\n\n"
                "## [repo 1.1.0] \u2014 2026-12-09\n\n- x\n\n## [repo 1.1.0] \u2014 2026-12-09\n\n- y\n")
        problems = rn.lint(rn.parse_changelog(text))
        self.assertEqual(len(problems), 3, problems)
        self.assertIn("web 5.2.0", problems[0])
        self.assertIn("web 5.1.0", problems[1])
        self.assertIn("two sections", problems[2])

    def test_plan_warns_when_the_tag_section_is_unreleased(self):
        with tempfile.TemporaryDirectory() as d:
            cl, tl, out = (os.path.join(d, n) for n in ("c.md", "t.txt", "o"))
            with open(cl, "w", encoding="utf-8") as fh:
                fh.write("# C\n\n## [web 5.1.0] \u2014 Unreleased\n\n- a\n")
            with open(tl, "w", encoding="utf-8") as fh:
                fh.write("web-v5.1.0\n")
            saida = io.StringIO()
            with contextlib.redirect_stdout(saida):
                rc = rn.main(["plan", "--changelog", cl, "--repo", REPO, "--all-tags", tl, "--out", out, "web-v5.1.0"])
            self.assertEqual(rc, 0)
            self.assertIn("::warning::web-v5.1.0", saida.getvalue())


if __name__ == "__main__":
    unittest.main()
