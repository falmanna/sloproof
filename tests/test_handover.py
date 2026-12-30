"""`handover` and `comments` on real repositories: what a change hands its reviewer."""

import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sloproof import changes
from sloproof.checks import comments, docs, handover
from sloproof.cli import main
from sloproof.context import App


class HeaderTest(unittest.TestCase):
    def test_conventional_headers_pass(self):
        for header in (
            "feat(odoo): work orders carry their asset",
            "fix: round totals half up",
            "refactor(laravel,vue)!: one storage service",
            'Revert "feat: dark mode"',
        ):
            self.assertIsNone(handover.header_problem(header, {}), header)

    def test_headers_a_reader_cannot_use(self):
        for header, says in (
            ("Update stuff", "not `type(scope)"),
            ("fix: updates", "says nothing"),
            ("chore: wip", "says nothing"),
            ("fixup! feat: dark mode", "squash it"),
            ("feat: " + "x" * 100, "over 100"),
        ):
            self.assertIn(says, handover.header_problem(header, {}), header)

    def test_types_and_length_come_from_the_config(self):
        self.assertIsNotNone(handover.header_problem("docs: a guide", {"types": ["feat"]}))
        self.assertIsNotNone(handover.header_problem("feat: twelve chars", {"max-subject": 10}))

    def test_a_template_left_unfilled_has_no_words_of_its_own(self):
        template = (
            "## Summary\n<!-- what and why -->\n\n## Checklist\n- [ ] Tests added for the flow\n"
            "- [x] Docs updated where a fact changed\n"
        )
        self.assertEqual(handover.description_words(template), 0)
        written = template + "Work orders now show their asset, so technicians stop asking."
        self.assertEqual(handover.description_words(written), 10)

    def test_a_code_block_outside_the_template_comments(self):
        self.assertFalse(handover.has_code_block("Totals round half up.\n<!--\n```\nx\n```\n-->"))
        self.assertFalse(handover.has_code_block("Run `sp check` before merging."))
        self.assertTrue(handover.has_code_block("Totals round:\n\n```python\nround(x)\n```\n"))
        self.assertTrue(handover.has_code_block("Totals round:\n~~~\nround(x)\n~~~\n"))


class CommentTest(unittest.TestCase):
    def rules(self, line, suffix=".ts", follows=False):
        return [rule for rule, _ in comments.classify(line, suffix, follows)]

    def test_comments_about_the_edit(self):
        for line, suffix in (
            ("// Updated to use the new client", ".ts"),
            ("    # Changed this so the totals round up", ".py"),
            ("// Now returns null when the user is missing", ".dart"),
            ("// NEW: scope the filter to the package", ".php"),
            ("// We changed this to read the rows once", ".ts"),
            ("<!-- Moved here from the header -->", ".vue"),
            ("  return total;  // as requested in review", ".ts"),
            ("// The old code searched every level", ".ts"),
        ):
            self.assertEqual(self.rules(line, suffix), ["edit-narration"], line)

    def test_placeholders_and_commented_out_code(self):
        self.assertEqual(self.rules("// ... rest of the code"), ["placeholder-comment"])
        self.assertEqual(self.rules("    // ..."), ["placeholder-comment"])
        for line in (
            "// const total = items.reduce(add, 0);",
            '// import { cn } from "@/lib/core/utils";',
            "// if (licence.isEmpty) {",
            "// $existing = User::where('sa_id', $id)->first();",
            "//   });",
            "// const { data } = useQuery()",
            "// return null;",
        ):
            self.assertEqual(
                self.rules(line, ".php" if "$" in line else ".ts"), ["commented-out-code"], line
            )

    def test_comments_that_say_what_the_code_does(self):
        for line, suffix in (
            ("// Read once per request, so the cap follows the settings.", ".ts"),
            ("/** Used to pass data between controllers and services. */", ".php"),
            ("// The level's own colour wins when an admin set one;", ".ts"),
            ("// `if (result) return null` narrows `result` here;", ".ts"),
            ("// $this->resource is a DatabaseNotification model.", ".php"),
            ("/// import 'firebase_options_prod.dart';", ".dart"),
            ("// Removed items stay in the bin for thirty days.", ".ts"),
            ("color: #fff; /* brand */", ".css"),
            ("# Changes", ".md"),
            ("const url = 'https://example.com'; // the API", ".ts"),
            ('    ("    # Changed this so it rounds up", ".py"),', ".py"),
            ("// Removed from the cache when it expires", ".ts"),
            ("// Switched to the fallback host when the primary is down", ".ts"),
            ("// Changed to true by the setup wizard", ".ts"),
            ("// Now we have the lock, so read the state", ".ts"),
            ("// Previously seen ids, so a retry skips them", ".ts"),
            ("# Keep the old version until the new one is verified", ".py"),
            ("# Fix: upstream bug #123 drops the header", ".py"),
            ("# The rest of the file holds the per-stack defaults", ".py"),
            ("// Existing code paths call this with null", ".ts"),
            ("// let n = number of rows", ".ts"),
        ):
            self.assertEqual(self.rules(line, suffix), [], line)

    def test_a_comment_that_continues_is_read_for_narration_anywhere_only(self):
        self.assertEqual(self.rules("# changed: Odoo writes it itself", ".py", True), [])
        self.assertEqual(
            self.rules("# the new code reads it once", ".py", True), ["edit-narration"]
        )


class ChangeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.git("init", "-q", "-b", "main")
        self.write("src/app.ts", "export const a = 1;\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "feat: start")
        self.git("checkout", "-qb", "change")
        self.env = mock.patch.dict(
            os.environ,
            {
                "SLOPROOF_BASE": "main",
                "GITHUB_BASE_REF": "",
                "GITHUB_EVENT_PATH": "",
                "GITHUB_ACTIONS": "",
            },
        )
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def git(self, *args):
        subprocess.run(
            ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=self.root, check=True
        )

    def write(self, path, text):
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(text, encoding="utf-8", newline="\n")

    def found(self, check):
        return sorted((d.path, d.rule) for d in check(App(self.root, "platform")))

    def test_a_small_change_with_good_commits_is_clean(self):
        self.write("src/app.ts", "export const a = 2;\n")
        self.git("commit", "-qam", "fix(app): a starts at two")
        self.assertEqual(self.found(handover.check), [])

    def test_commits_are_read_only_where_they_land_as_they_are(self):
        self.write("src/app.ts", "export const a = 2;\n")
        self.git("commit", "-qam", "updates")
        self.assertEqual(self.found(handover.check), [])  # squashed: only the title lands
        self.write(".sloproof/config.toml", '[handover]\nmerge = "merge"\n')
        self.assertEqual(self.found(handover.check), [("", "commit-message")])

    def test_vague_commits_are_reported_and_merges_are_not(self):
        self.write(".sloproof/config.toml", '[handover]\nmerge = "rebase"\n')
        self.write("src/app.ts", "export const a = 2;\n")
        self.git("commit", "-qam", "updates")
        self.git("checkout", "-qb", "side", "main")
        self.write("src/other.ts", "export const b = 1;\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "feat: b")
        self.git("checkout", "-q", "change")
        self.git("merge", "-q", "--no-edit", "side")
        self.assertEqual(self.found(handover.check), [("", "commit-message")])

    def test_a_doc_the_change_edits_may_not_grow(self):
        self.git("checkout", "-q", "main")
        block = "<!-- sloproof:begin rules -->\nShared.\n<!-- sloproof:end rules -->\n"
        self.write("README.md", "# app\n\nWhat it is for, in a few words.\n")
        self.write("AGENTS.md", f"# app\n\nRun it with make.\n\n{block}")
        self.write(
            "docs/guide.md",
            "Step 0 of the guide says one thing.\nStep 1 of the guide says one thing.\nStep 2 of the guide says one thing.\nStep 3 of the guide says one thing.\nStep 4 of the guide says one thing.\nStep 5 of the guide says one thing.\nStep 6 of the guide says one thing.\nStep 7 of the guide says one thing.\nStep 8 of the guide says one thing.\nStep 9 of the guide says one thing.\n",
        )
        self.write(".claude/skills/vendor/SKILL.md", "Vendor skill.\n")
        self.write(".claude/skills/ours/SKILL.md", "Our skill.\n")
        self.write("skills-lock.json", '{"version": 1, "skills": {"vendor": {}}}\n')
        self.git("add", "-A")
        self.git("commit", "-qm", "docs: start")
        self.git("checkout", "-q", "change")
        self.git("merge", "-q", "--ff-only", "main")
        self.assertEqual(self.found(docs.growth), [])

        self.write("README.md", "# app\n\nWhat it is for, briefly.\n")  # shorter
        self.write(
            "AGENTS.md",
            f"# app\n\nRun it with make.\n\n{block.replace('Shared.', 'Shared, now longer.')}",
        )
        self.write("docs/new.md", "A whole new doc with many words in it.\n")  # judged by `docs`
        self.write(".claude/skills/vendor/SKILL.md", "Vendor skill, updated upstream.\n")
        self.assertEqual(self.found(docs.growth), [])

        self.write("AGENTS.md", f"# app\n\nRun it with make, then test.\n\n{block}")
        self.write(".claude/skills/ours/SKILL.md", "Our skill, which grew.\n")
        self.git("mv", "docs/guide.md", "docs/manual.md")
        self.write(
            "docs/manual.md",
            "Step 0 of the guide says one thing.\nStep 1 of the guide says one thing.\nStep 2 of the guide says one thing.\nStep 3 of the guide says one thing.\nStep 4 of the guide says one thing.\nStep 5 of the guide says one thing.\nStep 6 of the guide says one thing.\nStep 7 of the guide says one thing.\nStep 8 of the guide says one thing.\nStep 9 of the guide says one thing.\nAnd one more.\n",
        )
        self.assertEqual(
            self.found(docs.growth),
            [
                (".claude/skills/ours/SKILL.md", "doc-grew"),
                ("AGENTS.md", "doc-grew"),
                ("docs/manual.md", "doc-grew"),
            ],
        )

    def test_size_is_checked_only_where_the_repository_sets_a_limit(self):
        self.write("src/big.ts", "export const x = 1;\n" * 5000)
        self.assertEqual(self.found(handover.check), [])

    def test_a_change_too_large_to_review_at_once(self):
        self.write(".sloproof/config.toml", "[handover]\nmax-lines = 500\n")
        self.write("src/big.ts", "export const x = 1;\n" * 500)
        self.write("package-lock.json", "{}\n" * 5000)
        self.write("src/models.d.ts", "type A = 1;\n" * 900)
        self.write(".gitattributes", "src/models.d.ts linguist-generated\n")
        shared = "".join(f"- rule {n}\n" for n in range(300))
        self.write(
            "AGENTS.md",
            f"# App\n\n<!-- sloproof:begin rules -->\n{shared}<!-- sloproof:end rules -->\n",
        )
        self.assertEqual(self.found(handover.check), [("", "change-too-large")])
        self.write("src/big.ts", "export const x = 1;\n" * 494)
        self.assertEqual(self.found(handover.check), [])

    def test_an_installed_copy_of_the_skills_is_not_the_change(self):
        self.write(".sloproof/config.toml", "[handover]\nmax-lines = 500\n")
        skill = self.root.resolve() / ".claude/skills/sloproof"
        self.write(".claude/skills/sloproof/SKILL.md", "line\n" * 450)
        self.write(".claude/skills/sloproof-final-pass/SKILL.md", "line\n" * 450)
        with mock.patch("sloproof.context.skill_dir", return_value=skill):
            self.assertEqual(self.found(handover.check), [])
        self.assertEqual(self.found(handover.check), [("", "change-too-large")])

    def test_lines_are_read_whatever_the_git_config_and_the_path(self):
        self.git("config", "diff.noprefix", "true")
        self.git("config", "diff.mnemonicPrefix", "true")
        self.write("src/app.ts", "export const a = 1;\n// Updated to use the new client\n")
        self.write("src/a b.ts", "export const b = 1;\n")
        self.write("src/é.ts", "export const c = 1;\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "feat: more")
        self.git("branch", "-f", "main")
        self.write("src/app.ts", "export const a = 1;\n// Updated to use the new client\n// x\n")
        self.write("src/a b.ts", "export const b = 1;\n// Now returns two\n")
        self.write("src/é.ts", "export const c = 1;\n+++ b/x\n// Now returns three\n")
        lines = changes.added_lines(App(self.root, "platform"), "main")
        self.assertEqual(lines["src/app.ts"], [(3, "// x")])
        self.assertEqual(lines["src/a b.ts"], [(2, "// Now returns two")])
        self.assertEqual(lines["src/é.ts"], [(2, "+++ b/x"), (3, "// Now returns three")])

    def test_the_pull_request_title_and_description(self):
        event = self.root / "event.json"
        event.write_text(json.dumps({"pull_request": {"title": "Stuff", "body": "## Summary\n"}}))
        with mock.patch.dict(os.environ, {"GITHUB_EVENT_PATH": str(event)}):
            self.assertEqual(self.found(handover.check), [("", "pr-description"), ("", "pr-title")])

    def test_a_description_with_code_or_over_the_repository_limit(self):
        body = "Totals now round half up, so invoices match their lines.\n\n```py\nround(x)\n```\n"
        event = self.root / "event.json"
        event.write_text(json.dumps({"pull_request": {"title": "fix: round totals", "body": body}}))
        with mock.patch.dict(os.environ, {"GITHUB_EVENT_PATH": str(event)}):
            self.assertEqual(self.found(handover.check), [("", "pr-description-code")])
            self.write(".sloproof/config.toml", "[handover]\nmax-description-words = 5\n")
            self.assertEqual(
                self.found(handover.check),
                [("", "pr-description-code"), ("", "pr-description-long")],
            )

    def test_comments_reads_only_the_lines_the_change_adds(self):
        self.write("src/app.ts", "// Updated to use the old client\nexport const a = 1;\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "feat: old")
        self.git("branch", "-f", "main")
        self.write(
            "src/app.ts",
            "// Updated to use the old client\nexport const a = 1;\n// Now returns two\n",
        )
        self.write("src/new.ts", "\n// ... rest of the code\n")
        found = comments.check(App(self.root, "platform"))
        self.assertEqual(
            sorted((d.path, d.line, d.rule) for d in found),
            [("src/app.ts", 3, "edit-narration"), ("src/new.ts", 2, "placeholder-comment")],
        )

    def test_a_grown_doc_is_shown_and_never_fails_the_run(self):
        self.write("AGENTS.md", "# app\n\nRun it with make.\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "docs: start")
        self.git("branch", "-f", "main")
        self.write("AGENTS.md", "# app\n\nRun it with make, then run the tests.\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["check", str(self.root), "--stack", "platform", "--only", "doc-growth"])
        self.assertEqual(code, 0)
        self.assertIn("AGENTS.md  doc-grew  grew from", out.getvalue())
        with contextlib.redirect_stdout(io.StringIO()):
            main(["check", str(self.root), "--only", "doc-growth", "--update"])
        self.assertFalse((self.root / ".sloproof/doc-growth.baseline.json").exists())

    def test_an_accepted_finding_holds_only_in_the_change_that_accepts_it(self):
        def run(*extra):
            with contextlib.redirect_stdout(io.StringIO()):
                return main(["check", str(self.root), "--only", "handover", *extra])

        self.write(".sloproof/config.toml", "[handover]\nmax-lines = 500\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "chore: limit the size of a change")
        self.git("branch", "-f", "main")
        self.write("src/big.ts", "export const x = 1;\n" * 600)
        self.git("add", "-A")
        self.git("commit", "-qm", "feat: a large first version")
        self.assertEqual(run(), 1)
        with contextlib.redirect_stdout(io.StringIO()):
            main(["check", str(self.root), "--stack", "platform", "--only", "docs", "--update"])
            scans = "secrets,vulnerabilities,misconfig"
            main(["check", str(self.root), "--stack", "platform", "--update", "--skip", scans])
        self.assertEqual(run(), 1)  # not accepted unless named
        self.assertEqual(run("--update"), 0)
        self.assertEqual(run(), 0)  # the baseline is part of this change
        self.git("add", "-A")
        self.git("commit", "-qm", "chore: accept the size")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--ff-only", "change")
        self.git("checkout", "-qb", "next")
        self.write("src/next.ts", "export const y = 1;\n" * 600)
        self.assertEqual(run(), 1)  # the earlier allowance is not inherited
        self.assertFalse((self.root / ".sloproof/handover.baseline.json").exists())


if __name__ == "__main__":
    unittest.main()
