"""Each tool's machine output, recorded, read into diagnostics."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sloproof.checks import tools
from sloproof.context import App
from sloproof.diagnostics import ToolError

ROOT = Path("/repo/app")


class ParserTest(unittest.TestCase):
    def test_ruff(self):
        text = json.dumps(
            [
                {
                    "code": "F401",
                    "message": "`os` imported but unused",
                    "filename": "/repo/app/a/b.py",
                    "location": {"row": 3, "column": 8},
                },
                {
                    "code": None,
                    "message": "SyntaxError",
                    "filename": "/repo/app/c.py",
                    "location": {"row": 1, "column": 1},
                },
            ]
        )
        found = tools.parse_ruff(text, ROOT)
        self.assertEqual(
            [(x.path, x.rule, x.line) for x in found],
            [("a/b.py", "F401", 3), ("c.py", "syntax-error", 1)],
        )

    def test_ruff_format_counts_a_file_once_and_leaves_syntax_errors_to_ruff(self):
        text = json.dumps(
            [
                {"code": "invalid-syntax", "filename": "/repo/app/py2.py"},
                {"code": "unformatted", "filename": "/repo/app/a.py"},
                {"code": "unformatted", "filename": "/repo/app/a.py"},
            ]
        )
        found = tools.parse_ruff_format(text, ROOT)
        self.assertEqual([(d.path, d.rule) for d in found], [("a.py", "unformatted")])
        self.assertEqual(tools.parse_ruff_format("", ROOT), [])

    def test_pint_reports_each_fixer(self):
        php_cs_fixer = (
            '{"about":"PHP CS Fixer 3.95.30 Adalbertus by Fabien Potencier, Dariusz Ruminski and contributors.",'
            '"files":[{"name":"app\\/A.php","appliedFixers":["single_quote","no_unused_imports"],'
            '"diff":"--- \\/repo\\/app\\/app\\/A.php\\n+++ \\/repo\\/app\\/app\\/A.php\\n"}],'
            '"time":{"total":0},"memory":0}'
        )
        agent = '{"tool":"pint","result":"fail","files":[{"path":"app\\/A.php","fixers":["single_quote","no_unused_imports"]}]}'
        for text in (php_cs_fixer, agent):
            with self.subTest(text=text[:20]):
                self.assertEqual(
                    [(x.path, x.rule) for x in tools.parse_pint(text, ROOT)],
                    [("app/A.php", "single_quote"), ("app/A.php", "no_unused_imports")],
                )

    def test_phpstan(self):
        text = json.dumps(
            {
                "totals": {"errors": 1, "file_errors": 2},
                "files": {
                    "/repo/app/app/Models/User.php": {
                        "errors": 2,
                        "messages": [
                            {
                                "message": "Relation 'posts' is not found",
                                "line": 12,
                                "identifier": "larastan.relationExistence",
                            },
                            {"message": "Old style", "line": 3},
                        ],
                    }
                },
                "errors": ["Ignored error pattern was not matched"],
            }
        )
        found = tools.parse_phpstan(text, ROOT)
        self.assertEqual(
            [(x.path, x.rule, x.line) for x in found],
            [
                ("app/Models/User.php", "larastan.relationExistence", 12),
                ("app/Models/User.php", "phpstan", 3),
                (".", "phpstan-error", None),
            ],
        )

    def test_phpstan_counts_a_trait_finding_once_in_the_trait(self):
        def undefined(model: str, line: int) -> dict:
            message = f"Call to an undefined static method App\\Models\\{model}::restored()."
            return {"message": message, "line": line, "identifier": "staticMethod.notFound"}

        trait = "/repo/app/app/Traits/Logs.php (in context of class App\\Models\\{})"
        text = json.dumps(
            {
                "files": {
                    trait.format("User"): {"messages": [undefined("User", 7)]},
                    trait.format("Post"): {
                        "messages": [undefined("Post", 7), undefined("Post", 9)]
                    },
                    "/repo/app/app/Models/Post.php": {
                        "messages": [undefined("Post", 3), undefined("Post", 3)]
                    },
                }
            }
        )
        found = tools.parse_phpstan(text, ROOT)
        self.assertEqual(
            sorted((x.path, x.line) for x in found),
            [
                ("app/Models/Post.php", 3),
                ("app/Models/Post.php", 3),
                ("app/Traits/Logs.php", 7),
                ("app/Traits/Logs.php", 9),
            ],
        )

    def test_eslint(self):
        text = json.dumps(
            [
                {
                    "filePath": "/repo/app/src/x.tsx",
                    "messages": [
                        {"ruleId": "max-lines", "message": "too long", "line": 301, "column": 1},
                        {"ruleId": None, "message": "Parsing error", "line": 2, "column": 4},
                    ],
                }
            ]
        )
        found = tools.parse_eslint(text, ROOT)
        self.assertEqual(
            [(x.path, x.rule) for x in found],
            [("src/x.tsx", "max-lines"), ("src/x.tsx", "parse-error")],
        )

    def test_eslint_lints_the_apps_source_unless_told(self):
        for section, targets in (
            ({}, ["src"]),
            ({"src": "."}, ["."]),
            ({"src": ".", "lint": ["app"]}, ["app"]),
        ):
            app = mock.Mock(stack="nextjs", dir=ROOT)
            app.section.return_value = section
            with (
                self.subTest(section),
                mock.patch.object(tools, "app_tool", return_value=["eslint"]),
                mock.patch.object(tools, "run", return_value=mock.Mock(stdout="[]")) as ran,
            ):
                tools.eslint(app)
                self.assertEqual(ran.call_args.args[0], ["eslint", "--format", "json", *targets])

    def test_oxlint(self):
        text = """{ "diagnostics": [
            {"message": "Unexpected token","severity": "error","filename": "src/broken.ts",
             "labels": [{"span": {"offset": 13,"length": 1,"line": 1,"column": 14}}]},
            {"message": "Expected === and instead saw ==","code": "eslint(eqeqeq)","severity": "error",
             "url": "https://oxc.rs/docs/guide/usage/linter/rules/eslint/eqeqeq.html",
             "help": "Prefer === operator","filename": "src/a.ts",
             "labels": [{"span": {"offset": 56,"length": 2,"line": 4,"column": 9}}]}],
            "number_of_files": 3, "number_of_rules": 97, "threads_count": 4, "start_time": 0.006 }"""
        self.assertEqual(
            [(d.path, d.rule, d.line, d.col) for d in tools.parse_oxlint(text, ROOT)],
            [("src/broken.ts", "parse-error", 1, 14), ("src/a.ts", "eslint(eqeqeq)", 4, 9)],
        )
        nothing = 'No files found to lint. Please check your paths.\n{ "diagnostics": [] }'
        with self.assertRaisesRegex(ToolError, "No files found"):
            tools.parse_oxlint(nothing, ROOT)

    def test_biome(self):
        def result(rule):
            place = {"artifactLocation": {"uri": "/repo/app/src/a.ts"}, "region": {"startLine": 2}}
            message = {"text": "An unexpected use of the debugger statement."}
            return {
                "ruleId": rule,
                "message": message,
                "locations": [{"physicalLocation": place}],
            }

        rule = "lint/suspicious/noDebugger"
        app = mock.Mock(stack="node", dir=ROOT, section=mock.Mock(return_value={}))
        for exit_code, rules, expected in (
            (0, [], []),
            (1, [rule], [("src/a.ts", rule, 2)]),
            (1, [], None),
            (1, ["fs/cantRead"], None),
        ):
            sarif = json.dumps({"runs": [{"results": [result(r) for r in rules]}]})
            ran = mock.Mock(returncode=exit_code, stdout=sarif, stderr="No files were processed")
            with (
                self.subTest(exit_code=exit_code, rules=rules),
                mock.patch.object(tools, "_uses", return_value=True),
                mock.patch.object(tools, "app_tool", return_value=["biome"]),
                mock.patch.object(tools, "run", return_value=ran),
            ):
                if expected is None:
                    self.assertRaisesRegex(ToolError, "No files were processed", tools.biome, app)
                else:
                    found = [(d.path, d.rule, d.line) for d in tools.biome(app)]
                    self.assertEqual(found, expected)

    def test_the_linters_an_app_uses(self):
        """One that is used and not installed fails; one that is not used finds nothing."""
        named = {"eslint": "eslint", "oxlint": "oxlint", "biome": "@biomejs/biome"}
        for packages, config, used in (
            ([], {}, ["eslint"]),
            (["oxlint"], {}, ["oxlint"]),
            (["biome"], {"biome.jsonc": "{} // defaults"}, ["biome"]),
            (["eslint", "oxlint"], {}, ["eslint", "oxlint"]),
            ([], {".oxlintrc.json": "{}"}, ["oxlint"]),
            (["biome"], {"biome.json": '{"linter": {"enabled": false}}'}, ["eslint"]),
        ):
            with (
                self.subTest(packages=packages, config=config),
                tempfile.TemporaryDirectory() as tmp,
            ):
                manifest = {"devDependencies": {named[p]: "1" for p in packages}}
                (Path(tmp) / "package.json").write_text(json.dumps(manifest), encoding="utf-8")
                for name, text in config.items():
                    (Path(tmp) / name).write_text(text, encoding="utf-8")
                failed = []
                for linter in named:
                    try:
                        self.assertEqual(getattr(tools, linter)(App(Path(tmp), "node")), [])
                    except ToolError as error:
                        self.assertIn(f"the app has no `{linter}`", str(error))
                        failed.append(linter)
                self.assertEqual(failed, used)

    def test_tsc(self):
        text = (
            "src/a.ts(12,5): error TS2322: Type 'string' is not assignable to type 'number'.\n"
            "  continuation line\n"
        )
        [found] = tools.parse_tsc(text, ROOT)
        self.assertEqual(
            (found.path, found.rule, found.line, found.col), ("src/a.ts", "TS2322", 12, 5)
        )

    def test_depcruise(self):
        text = json.dumps(
            {
                "summary": {
                    "violations": [
                        {
                            "from": "src/a.ts",
                            "to": "src/b.ts",
                            "rule": {"name": "no-circular"},
                            "cycle": [{"name": "src/b.ts"}, {"name": "src/a.ts"}],
                        },
                        {"from": "src/o.ts", "to": "src/o.ts", "rule": {"name": "no-orphans"}},
                        {
                            "from": "src/features/x/a.ts",
                            "to": "src/features/y/b.ts",
                            "rule": {"name": "no-cross-feature"},
                        },
                    ]
                }
            }
        )
        messages = [x.message for x in tools.parse_depcruise(text)]
        self.assertEqual(
            messages,
            [
                "cycle: src/a.ts -> src/b.ts -> src/a.ts",
                "nothing imports it",
                "imports src/features/y/b.ts",
            ],
        )

    def test_knip(self):
        text = json.dumps(
            {
                "issues": [
                    {"file": "public/sw.js", "files": [{"name": "public/sw.js"}], "exports": []},
                    {
                        "file": "src/a.ts",
                        "owners": [],
                        "files": [],
                        "exports": [{"name": "FOO", "line": 3, "col": 14}],
                        "types": [{"name": "Bar", "line": 9, "col": 13}],
                        "enumMembers": [{"namespace": "Color", "name": "Red", "line": 2, "col": 3}],
                        "duplicates": [
                            [{"name": "Foo", "line": 3, "col": 14}, {"name": "default"}]
                        ],
                        "catalog": [],
                    },
                ]
            }
        )
        found = tools.parse_knip(text)
        self.assertEqual(
            [(x.path, x.rule, x.message, x.line) for x in found],
            [
                ("public/sw.js", "files", "unused file", None),
                ("src/a.ts", "exports", "unused export: FOO", 3),
                ("src/a.ts", "types", "unused exported type: Bar", 9),
                ("src/a.ts", "enumMembers", "unused enum member: Color.Red", 2),
                ("src/a.ts", "duplicates", "exported twice: Foo, default", 3),
            ],
        )

    def test_dart_analyze(self):
        text = (
            "Analyzing app...\n"
            "INFO|LINT|PREFER_CONST_CONSTRUCTORS|/repo/app/lib/a.dart|4|9|12|Use 'const' with the constructor\n"
            "ERROR|COMPILE_TIME_ERROR|UNDEFINED_IDENTIFIER|/repo/app/lib/b.dart|1|1|3|Undefined name 'x\\|y'\n"
        )
        found = tools.parse_dart_analyze(text, ROOT)
        self.assertEqual(
            [(x.path, x.rule, x.line) for x in found],
            [
                ("lib/a.dart", "prefer_const_constructors", 4),
                ("lib/b.dart", "undefined_identifier", 1),
            ],
        )
        self.assertEqual(found[1].message, "Undefined name 'x|y'")

    def test_dart_analyze_that_dies_is_no_clean_app(self):
        died = mock.Mock(returncode=1, stdout="", stderr="The analysis server shut down")
        with (
            mock.patch.object(tools, "app_tool", return_value=["dart"]),
            mock.patch.object(tools, "run", return_value=died),
            self.assertRaisesRegex(ToolError, "server shut down"),
        ):
            tools.dart_analyze(mock.Mock(dir=ROOT))

    def test_dart_format(self):
        text = "Changed lib/a.dart\nFormatted 3 files (1 changed) in 0.1 seconds.\n"
        self.assertEqual([x.path for x in tools.parse_dart_format(text, ROOT)], ["lib/a.dart"])

    def test_actionlint(self):
        text = json.dumps(
            [
                {
                    "message": "bad",
                    "filepath": ".github/workflows/a.yml",
                    "line": 3,
                    "column": 5,
                    "kind": "expression",
                }
            ]
        )
        [found] = tools.parse_actionlint(text, ROOT)
        self.assertEqual((found.path, found.rule), (".github/workflows/a.yml", "expression"))
        self.assertEqual(tools.parse_actionlint("", ROOT), [])

    def test_shellcheck(self):
        text = json.dumps(
            {
                "comments": [
                    {
                        "file": "run.sh",
                        "line": 2,
                        "column": 1,
                        "code": 2086,
                        "message": "Double quote",
                    },
                ]
            }
        )
        self.assertEqual(tools.parse_shellcheck(text)[0].rule, "SC2086")

    def test_sarif(self):
        text = json.dumps(
            {
                "runs": [
                    {
                        "results": [
                            {
                                "ruleId": "zizmor/unpinned-uses",
                                "message": {"text": "unpinned"},
                                "locations": [
                                    {
                                        "physicalLocation": {
                                            "artifactLocation": {"uri": ".github/workflows/a.yml"},
                                            "region": {"startLine": 7, "startColumn": 9},
                                        }
                                    }
                                ],
                            }
                        ]
                    }
                ]
            }
        )
        [found] = tools.parse_sarif(text, ROOT)
        self.assertEqual((found.path, found.line), (".github/workflows/a.yml", 7))


if __name__ == "__main__":
    unittest.main()
