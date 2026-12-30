"""The security, duplication, complexity and Opengrep checks: each tool's output, recorded, read
into diagnostics; and the pinned-binary download."""

import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from sloproof import toolchain
from sloproof.checks import complexity, duplication, opengrep, security
from sloproof.context import App
from sloproof.diagnostics import ToolError

ROOT = Path("/repo/app")
SKILL = Path(__file__).resolve().parents[1] / "skills" / "sloproof"

TRIVY = {
    "Results": [
        {
            "Target": "apps/web/package-lock.json",
            "Vulnerabilities": [
                {
                    "VulnerabilityID": "CVE-1",
                    "PkgName": "axios",
                    "InstalledVersion": "1.0.0",
                    "FixedVersion": "1.2.0",
                    "Severity": "HIGH",
                    "Title": "SSRF",
                },
                {
                    "VulnerabilityID": "CVE-2",
                    "PkgName": "axios",
                    "InstalledVersion": "1.0.0",
                    "FixedVersion": "",
                    "Severity": "CRITICAL",
                    "Title": "no fix yet",
                },
                {
                    "VulnerabilityID": "CVE-3",
                    "PkgName": "lodash",
                    "InstalledVersion": "4.0.0",
                    "FixedVersion": "4.1.0",
                    "Severity": "MEDIUM",
                    "Title": "below the bar",
                },
            ],
        },
        {
            "Target": "config/services.php",
            "Secrets": [
                {
                    "RuleID": "aws-access-key-id",
                    "Title": "AWS Access Key ID",
                    "StartLine": 30,
                    "Match": "'key' => '****'",
                }
            ],
        },
        {
            "Target": "Dockerfile",
            "Misconfigurations": [
                {
                    "ID": "DS-0002",
                    "Title": "Image user should not be 'root'",
                    "Resolution": "Add 'USER <non root user name>' line to the Dockerfile.",
                    "Severity": "HIGH",
                    "Status": "FAIL",
                    "CauseMetadata": {"StartLine": 3},
                },
                {"ID": "DS-0026", "Title": "No HEALTHCHECK", "Severity": "LOW", "Status": "FAIL"},
            ],
        },
    ]
}


class SecurityTest(unittest.TestCase):
    def test_vulnerabilities_need_a_fix_and_the_severity(self):
        found = security.parse_vulnerabilities(TRIVY, ["HIGH", "CRITICAL"])
        self.assertEqual(
            [(d.path, d.rule) for d in found], [("apps/web/package-lock.json", "CVE-1")]
        )
        self.assertIn("axios 1.0.0", found[0].message)
        self.assertIn("fixed in 1.2.0", found[0].message)

    def test_secrets_never_repeat_the_value(self):
        (found,) = security.parse_secrets(TRIVY)
        self.assertEqual(
            (found.path, found.rule, found.line), ("config/services.php", "aws-access-key-id", 30)
        )
        self.assertNotIn("****", found.message)

    def test_misconfig_keeps_failures_at_the_severity(self):
        (found,) = security.parse_misconfig(TRIVY, ["HIGH", "CRITICAL"])
        self.assertEqual((found.rule, found.line), ("DS-0002", 3))
        self.assertTrue(found.message.endswith("line to the Dockerfile"))


class DuplicationTest(unittest.TestCase):
    def test_each_copy_is_a_finding_in_its_own_file(self):
        report = {
            "duplicates": [
                {
                    "lines": 12,
                    "firstFile": {"name": "/repo/app/src/a.ts", "start": 3, "end": 14},
                    "secondFile": {"name": "/repo/app/src/b.ts", "start": 40, "end": 51},
                }
            ]
        }
        found = duplication.parse(report, ROOT)
        self.assertEqual([(d.path, d.line) for d in found], [("src/a.ts", 3), ("src/b.ts", 40)])
        self.assertEqual(found[0].message, "12 lines repeat src/b.ts:40-51")


class ComplexityTest(unittest.TestCase):
    def test_phpmd(self):
        text = json.dumps(
            {
                "files": [
                    {
                        "file": "/repo/app/app/Services/Report.php",
                        "violations": [
                            {
                                "rule": "CyclomaticComplexity",
                                "description": "The method run() has a Cyclomatic Complexity of 19. ",
                                "beginLine": 40,
                            }
                        ],
                    }
                ]
            }
        )
        (found,) = complexity.parse_phpmd(text, ROOT)
        self.assertEqual(
            (found.path, found.rule, found.line),
            ("app/Services/Report.php", "CyclomaticComplexity", 40),
        )

    def test_eslint_parse_errors_are_not_complexity(self):
        text = json.dumps(
            [
                {
                    "filePath": "/repo/app/src/a.ts",
                    "messages": [
                        {"ruleId": None, "message": "Parsing error", "line": 1, "column": 1},
                        {
                            "ruleId": "complexity",
                            "message": "complexity of 20",
                            "line": 5,
                            "column": 1,
                        },
                    ],
                }
            ]
        )
        self.assertEqual([d.rule for d in complexity.parse_eslint(text, ROOT)], ["complexity"])

    def test_dart_measures_are_held_to_the_limits(self):
        text = json.dumps(
            [
                {
                    "file": "lib/a.dart",
                    "line": 4,
                    "name": "build",
                    "complexity": 21,
                    "params": 1,
                    "statements": 12,
                },
                {
                    "file": "lib/a.dart",
                    "line": 40,
                    "name": "save",
                    "complexity": 3,
                    "params": 11,
                    "statements": 101,
                },
                {
                    "file": "lib/b.dart",
                    "line": 1,
                    "name": "ok",
                    "complexity": 15,
                    "params": 10,
                    "statements": 100,
                },
            ]
        )
        found = complexity.parse_dart(text, complexity.LIMITS)
        self.assertEqual(
            [(d.line, d.rule) for d in found],
            [(4, "complexity"), (40, "max-params"), (40, "max-statements")],
        )
        self.assertEqual(found[0].message, "`build` has a complexity of 21. Maximum allowed is 15.")

    def test_the_app_sets_its_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp)
            (app_dir / ".sloproof").mkdir()
            (app_dir / ".sloproof" / "config.toml").write_text(
                'stack = "vue"\n[complexity]\nmax-params = 5\n', encoding="utf-8"
            )
            limits = complexity.limits(App(app_dir))
        self.assertEqual(limits, {"max-complexity": 15, "max-params": 5, "max-statements": 100})


class OpengrepParseTest(unittest.TestCase):
    def test_results_become_diagnostics(self):
        text = json.dumps(
            {
                "results": [
                    {
                        "check_id": "env-outside-config",
                        "path": "app/Http/Middleware/VerifyApiKey.php",
                        "start": {"line": 35, "col": 35},
                        "extra": {"message": "`env()` returns null once the config is cached"},
                    }
                ],
                "errors": [],
            }
        )
        (found,) = opengrep.parse(text, ROOT)
        self.assertEqual(found.where(), "app/Http/Middleware/VerifyApiKey.php:35:35")
        self.assertEqual(found.rule, "env-outside-config")

    def test_a_failed_run_is_an_error(self):
        text = json.dumps({"results": [], "errors": [{"level": "error", "message": "bad rule"}]})
        with self.assertRaises(ToolError):
            opengrep.parse(text, ROOT)


class OpengrepRenderTest(unittest.TestCase):
    def test_rules_take_the_apps_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / ".sloproof").mkdir()
            (Path(tmp) / ".sloproof" / "config.toml").write_text(
                '[nextjs]\nsrc = "."\nenv-modules = ["config/env.ts"]\n', encoding="utf-8"
            )
            text = opengrep.render(
                'include: ["{source}"]\nexclude: {env-modules}\n', App(Path(tmp), "nextjs")
            )
        self.assertEqual(text, 'include: ["**"]\nexclude: ["config/env.ts"]\n')


class BinaryToolTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.env = mock.patch.dict(os.environ, {"SLOPROOF_CACHE": str(self.dir / "cache")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def _pin(self, asset: Path, digest: str):
        where = toolchain._platform()
        spec = {
            "version": "1.0",
            "url": asset.parent.as_uri() + "/{asset}",
            "assets": {where: [asset.name, digest]},
        }
        return mock.patch.object(toolchain, "pins", return_value={"binary": {"tool": spec}})

    def _archive(self, name: str) -> Path:
        script = b"#!/bin/sh\necho tool 1.0\n"
        path = self.dir / name
        if name.endswith(".zip"):
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("tool", script)
        else:
            with tarfile.open(path, "w:gz") as archive:
                info = tarfile.TarInfo("tool")
                info.size = len(script)
                archive.addfile(info, io.BytesIO(script))
        return path

    def test_downloads_checks_and_unpacks_once(self):
        for name in ("tool.tar.gz", "tool.zip"):
            asset = self._archive(name)
            with self._pin(asset, hashlib.sha256(asset.read_bytes()).hexdigest()):
                (binary,) = toolchain.binary_tool("tool")
                self.assertEqual(Path(binary).read_bytes().splitlines()[1], b"echo tool 1.0")
                asset.unlink()
                self.assertEqual(toolchain.binary_tool("tool"), [binary])
            Path(binary).unlink()

    def test_checks_that_need_a_tool_at_once_install_it_once(self):
        asset = self._archive("tool.tar.gz")
        start = threading.Barrier(4)
        downloads = []

        def download(*args, **kwargs):
            downloads.append(args)
            return urlopen(*args, **kwargs)

        def install(_):
            start.wait()
            return toolchain.binary_tool("tool")

        urlopen = toolchain.urllib.request.urlopen
        with (
            self._pin(asset, hashlib.sha256(asset.read_bytes()).hexdigest()),
            mock.patch.object(toolchain.urllib.request, "urlopen", download),
            ThreadPoolExecutor(4) as pool,
        ):
            found = list(pool.map(install, range(4)))
        self.assertEqual(len(downloads), 1)
        self.assertEqual(found, [found[0]] * 4)

    def test_a_second_run_waits_for_the_first_to_install(self):
        holder = (
            "import sys; from sloproof import toolchain\n"
            "with toolchain._machine_lock('binary_tool'):\n"
            "    print('held', flush=True); sys.stdin.read()\n"
        )
        asset = self._archive("tool.tar.gz")
        scripts = str(Path(toolchain.__file__).parents[1])
        with (
            self._pin(asset, hashlib.sha256(asset.read_bytes()).hexdigest()),
            ThreadPoolExecutor(1) as pool,
            subprocess.Popen(
                [sys.executable, "-c", holder],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                env={**os.environ, "PYTHONPATH": scripts},
            ) as other,
        ):
            other.stdout.readline()
            waiting = pool.submit(toolchain.binary_tool, "tool")
            with self.assertRaises(TimeoutError):
                waiting.result(timeout=0.5)
            other.stdin.close()
            self.assertTrue(Path(waiting.result(timeout=30)[0]).exists())

    def test_a_file_placed_again_is_not_rewritten_while_another_run_reads_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp, "config.mjs"), Path(tmp, "placed.mjs")
            source.write_text("export default 1;\n", encoding="utf-8")
            toolchain._placed(source, target)
            placed = target.stat().st_mtime_ns, target.stat().st_ino
            toolchain._placed.__wrapped__.cache_clear()
            toolchain._placed(source, target)
            self.assertEqual((target.stat().st_mtime_ns, target.stat().st_ino), placed)

    def test_a_wrong_digest_is_refused(self):
        asset = self._archive("tool.tar.gz")
        with self._pin(asset, "0" * 64), self.assertRaises(ToolError):
            toolchain.binary_tool("tool")


@unittest.skipUnless(
    os.environ.get("SLOPROOF_TOOL_TESTS"),
    "set SLOPROOF_TOOL_TESTS=1 to run the pinned Opengrep",
)
class OpengrepRulesTest(unittest.TestCase):
    """The rules on their annotated test cases (`tests/opengrep/`), and the rules whose path
    filters the test mode cannot see on a small app."""

    def test_annotated_cases(self):
        result = subprocess.run(
            [
                *toolchain.binary_tool("opengrep"),
                "scan",
                "--test",
                "--config",
                str(SKILL / "assets" / "opengrep"),
                ".",
            ],
            cwd=Path(__file__).parent / "opengrep",
            capture_output=True,
            text=True,
        )
        self.assertIn(
            "All tests passed", result.stdout + result.stderr, result.stdout + result.stderr
        )

    def test_path_rules(self):
        files = {
            "src/features/jobs/server/service.ts": "export const x = process.env.DB_URL;\n",
            "src/features/jobs/server/index.ts": 'import "server-only";\nexport { x } from "./service";\n',
            "src/lib/env.ts": "export const env = process.env.DB_URL;\n",
            "src/instrumentation.ts": 'export const edge = process.env.NEXT_RUNTIME === "edge";\n',
            "src/components/index.ts": 'export { Button } from "./Button";\nexport * from "./Card";\n',
            "src/ui/index.tsx": '"use client";\nimport Dialog from "./Dialog";\nexport default Dialog;\n',
            "src/notes/index.ts": "// the notes feature: its pages import from each file\n",
            "src/features/mail/server/send.ts": 'import "server-only"; // never in a client bundle\n',
            "tests/server/api.spec.ts": 'await fetch("/api/jobs");\n',
            "tests/server/jobs.spec.ts": "const url = process.env.BASE_URL;\n",
        }
        with tempfile.TemporaryDirectory() as tmp:
            for path, text in files.items():
                (Path(tmp) / path).parent.mkdir(parents=True, exist_ok=True)
                (Path(tmp) / path).write_text(text, encoding="utf-8")
            nextjs = sorted((d.path, d.rule) for d in opengrep.check(App(Path(tmp), "nextjs")))
            react = sorted((d.path, d.rule) for d in opengrep.check(App(Path(tmp), "react")))
        self.assertEqual(
            nextjs,
            [
                ("src/features/jobs/server/service.ts", "process-env-outside-env-modules"),
                ("src/features/jobs/server/service.ts", "server-file-without-server-only"),
            ],
        )
        self.assertIn(("src/components/index.ts", "barrel-file"), react)
        self.assertIn(("src/ui/index.tsx", "barrel-file"), react)
        self.assertNotIn(("src/notes/index.ts", "barrel-file"), react)
        self.assertNotIn(("src/features/jobs/server/index.ts", "barrel-file"), react)

    def test_a_call_in_a_test_needs_no_timeout(self):
        calls = {
            "odoo": (
                "sale_x/{}a.py",
                "import urllib.request\nurllib.request.urlopen(url)\n",
                "tests/",
            ),
            "laravel": ("{}Pay.php", "<?php\n$a = new \\GuzzleHttp\\Client();\n", "tests/"),
            "node": ("{}pay.ts", "await fetch(url);\n", "tests/"),
            "flutter": ("{}pay.dart", "final a = await http.get(url);\n", "integration_test/"),
        }
        source = {"laravel": "app/", "node": "src/", "flutter": "lib/"}
        for stack, (path, text, tests) in calls.items():
            with self.subTest(stack), tempfile.TemporaryDirectory() as tmp:
                code = path.format(source.get(stack, ""))
                for file in (code, path.format(tests), "sale_x/__manifest__.py"):
                    (Path(tmp) / file).parent.mkdir(parents=True, exist_ok=True)
                    (Path(tmp) / file).write_text(text, encoding="utf-8")
                (Path(tmp) / "sale_x/__manifest__.py").write_text("{}\n", encoding="utf-8")
                found = [(d.path, d.rule) for d in opengrep.check(App(Path(tmp), stack))]
                self.assertEqual(found, [(code, "call-without-timeout")])

    def test_each_stack_scans_only_its_own_source(self):
        files = {
            ".sloproof/config.toml": (
                'stack = ["vue", "node", "laravel"]\n'
                '[node]\nsrc = "server"\n[node.layout]\nroots = ["server"]\n'
            ),
            "src/a.ts": "export const a = (x: any) => x;\n",
            "server/b.ts": "export const b = (x: any) => x;\n",
            "scripts/c.ts": "export const c = (x: any) => x;\n",
            "e2e/d.spec.ts": "export const d = (x: any) => x;\n",
            "app/Report.php": "<?php\n$key = env('KEY');\n",
            "database/seeders/Seed.php": "<?php\n$key = env('KEY');\n",
        }
        with tempfile.TemporaryDirectory() as tmp:
            for path, text in files.items():
                (Path(tmp) / path).parent.mkdir(parents=True, exist_ok=True)
                (Path(tmp) / path).write_text(text, encoding="utf-8")
            found = {
                stack: sorted((d.path, d.rule) for d in opengrep.check(App(Path(tmp), stack)))
                for stack in ("vue", "node", "laravel")
            }
        self.assertEqual(
            found["vue"],
            [("e2e/d.spec.ts", "explicit-any"), ("src/a.ts", "explicit-any")],
            "the first web stack reads the tests",
        )
        self.assertEqual(found["node"], [("server/b.ts", "explicit-any")])
        self.assertEqual(found["laravel"], [("app/Report.php", "env-outside-config")])

    def test_every_stack_finds_ignore_comments_and_nosemgrep_hides_nothing(self):
        cases = {
            "odoo": ("addons/sale_x/tests/test_a.py", "import os  # noqa: F401\n"),
            "laravel": ("tests/ATest.php", "<?php\n// @phpstan-ignore-next-line\n$a = 1;\n"),
            "react": ("src/a.ts", "// eslint-disable-next-line\nexport const a = 1;\n"),
            "vue": ("src/a.vue", "<template>\n  <!-- eslint-disable -->\n</template>\n"),
            "nextjs": ("src/a.ts", "/* eslint-disable */\nexport const a = 1;\n"),
            "node": ("src/a.ts", "// jscpd:ignore-start\nexport const a = 1;\n"),
            "flutter": ("integration_test/a_test.dart", "// ignore: avoid_print\nvoid main() {}\n"),
        }
        for stack, (path, text) in cases.items():
            with self.subTest(stack), tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / path).parent.mkdir(parents=True)
                (Path(tmp) / path).write_text(text, encoding="utf-8")
                (Path(tmp) / "lib").mkdir(exist_ok=True)
                found = {(d.path, d.rule) for d in opengrep.check(App(Path(tmp), stack))}
                self.assertIn((path, "ignore-comment"), found)
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "src").mkdir()
            (Path(tmp) / "src/a.ts").write_text(
                "export const a = (x: any) => x; // nosemgrep\n", encoding="utf-8"
            )
            found = [(d.path, d.rule) for d in opengrep.check(App(Path(tmp), "node"))]
        self.assertEqual(found, [("src/a.ts", "explicit-any")])


if __name__ == "__main__":
    unittest.main()
