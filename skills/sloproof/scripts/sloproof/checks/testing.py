"""`test-code`: how every test in the repository is written, wherever it sits.

It reads each test file, in any app or in a suite outside them, and holds it to the shared *Tests*
rules a pattern can see, per language:

- `test-without-assertion`: a test that asserts nothing, neither itself nor through a helper of
  its file;
- `test-fixed-wait`: a wait for a fixed time, so the test is slow when the time is too long and
  fails when it is too short;
- `test-long-timeout`: a test or a step given more time than the runner's default, which hides
  what is slow;
- `test-retry`: a failed test run again until it passes, in the test or in the runner's config,
  which hides that it is flaky;
- `test-markup-selector`, `test-unretried-assertion`: a Playwright selector that names a class, an
  id, a child or XPath, and an assertion on a value read once from the page: they tie the test to
  how the screen is built and timed instead of what the user sees.

Unlike `tamper`, which reads what a change does to the tests, it reads them all, so the tests a
repository already has are its baseline.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from .. import changes
from ..context import SKIP_DIRS, App
from ..diagnostics import Diagnostic
from ..globs import matches

TEST_PATH = re.compile(
    r"(^|/)(tests?|e2e|integration_test|__tests__)/|" + changes.TEST_FILE.pattern
)
SCRIPT, PYTHON, PHP, DART = r"\.[cm]?[jt]sx?$", r"\.py$", r"\.php$", r"\.dart$"
TITLE = r"(?:<[^>(]*>)?\(\s*(?:\"([^\"\n]+)|'([^'\n]+)|`([^`]+))"
NAMED = (
    r"(?<![\w.$>])(?:it|test)(?:\.(?:only|skip|todo|fixme|concurrent|sequential|"
    r"each(?:\s*`[^`]*`|(?:<[^>(]*>)?\((?:[^()]|\((?:[^()]|\([^()]*\))*+\))*+\))))*" + TITLE
)
"""A test opened by a call that names it, in Pest, Jest, Vitest, Playwright and Dart."""
TEST_CASES = {
    PYTHON: r"^\s*(?:async\s+)?def\s+(test\w*)",
    PHP: r"(?:#\[(?:[^\]]*[\\,\s])?Test\b[^\]]*\]|\*\s*@test\b)[^{]*?\bfunction\s+(\w+)\s*\("
    r"|(?<!private )(?<!protected )(?<!private static )(?<!protected static )"
    r"function\s+(test\w*)\s*\(|" + NAMED,
    SCRIPT: NAMED,
    DART: NAMED + r"|\b(?:testWidgets|patrolTest|blocTest|property)" + TITLE,
}
FIXTURE = re.compile(
    r"@[\w.]*fixture\b(?:\([^)]*\))?[^\n]*\n(?:[ \t]*@[^\n]*\n)*[ \t]*(?:async\s+)?def\s+\w+"
)
"""A pytest fixture, which is no test whatever its name."""
ASSERTION = re.compile(
    r"\bassert\b|(?i:assert|expect|verify)\w*\s*[(<]"
    r"|\b(?:raises|warns|fail|start_tour|browser_js)\s*\("
    r"|\.should\s*[(.]|\bshould(?:Not)?(?:Receive|HaveReceived)\s*\("
    r"|->throws(?:If|Unless|NoExceptions)?\("  # Pest
    r"|\bcy\.contains\(|\bfind(?:All)?By\w+\("  # Cypress and Testing Library fail without a match
    r"|\bexpect:"  # Dart's `blocTest`
)
HELPERS = {
    PYTHON: r"^[ \t]*(?:async\s+)?def\s+(\w+)",
    PHP: r"\bfunction\s+(\w+)\s*\(",
    SCRIPT: r"\bfunction\s+(\w+)\s*(?:<[^>(]*>)?\("
    r"|^[ \t]+(?:async\s+)?(?!(?:if|for|while|switch|catch|function|return)\b)(\w+)"  # a method
    r"\s*\([^()]*\)\s*(?::[^={\n]+)?\{"
    r"|\bconst\s+(\w+)\s*=\s*(?:async\s*)?(?:\([^()]*\)|\w+)\s*(?::[^=\n]+)?=>",
    DART: r"^[ \t]*[\w<>?, ]+[>?\w]\s+(?!if\b)(\w+)\([^()]*\)\s*(?:async\s*)?(?:\{|=>)",
}

BLOCK = re.compile(
    r"^[ \t]*(?:(?:export|default|abstract|final|sealed)\s+)*class\s"
    r"|^[ \t]*(?:test\.)?(?:describe|context|group)\b[\w.]*\(",
    re.MULTILINE,
)
"""What holds tests, and so ends the test or the function above it."""

OVER_30S = (
    r"(?:(?!30_?000\b)(?:[3-9]\d_?\d{3}|\d{3}_?\d{3}|\d{1,3}_\d{3}_\d{3}|\d{7,})\b"
    r"|(?:3[1-9]|[4-9]\d|\d{3,})\s*\*\s*1_?000\b|\d+\s*\*\s*60\s*\*\s*1_?000\b)"
)
"""More than 30,000 milliseconds, all a Playwright test has by default."""
WITHIN_30S = r"\(\s*(?:const\s+)?Duration\(\s*seconds:\s*(?:[12]?\d|30)\s*\)"
"""No more than a Dart test's default."""
ARGUMENTS = r"(?:[^()]|\([^()]*\))*"
"""A call's arguments, up to its own closing bracket."""
MESSAGES = {
    "test-without-assertion": "`{}` asserts nothing: assert what the user and the data end up with",
    "test-fixed-wait": "a fixed wait: wait for what shows the step is done",
    "test-long-timeout": "more time than the runner's default: find what is slow, and fix it",
    "test-retry": "a retry hides a flaky test: find why it fails, and fix or delete it",
    "test-markup-selector": "a selector naming markup: find it by role, label or text",
    "test-unretried-assertion": "asserts a value read once: assert on the locator, so it retries",
}
IN_TESTS = [  # the files' language, the rule, and what breaks it in them
    (SCRIPT, "test-fixed-wait", r"\.waitForTimeout\("),
    # A zero wait only lets pending work run.
    (
        SCRIPT,
        "test-fixed-wait",
        r"\bnew Promise(?:<[^>]*>)?\([^;]{0,80}?\bsetTimeout\(\s*\w+\s*,(?!\s*0\s*\))"
        r"|\bawait\s+(?:setTimeout|sleep|delay)\(\s*[1-9]|\bcy\.wait\(\s*\d",
    ),
    (PYTHON, "test-fixed-wait", r"(?<![\w.])(?<!def )(?:(?:time|asyncio)\.)?sleep\((?!\s*0?\s*\))"),
    (
        PHP,
        "test-fixed-wait",
        r"(?<![\w>:$])(?<!function )u?sleep\(|->pause\(\s*\d",  # Dusk's `pause`
    ),
    (
        DART,
        "test-fixed-wait",
        r"\bawait\s+Future(?:<[^>]*>)?\.delayed\((?!\s*Duration\.zero)|(?<![\w.])sleep\(",
    ),
    (
        SCRIPT,
        "test-long-timeout",
        r"\btest\.slow\(|\btimeout:\s*"
        + OVER_30S
        + r"|\b(?:test|jest)\.setTimeout\(\s*(?:0\s*\)|[A-Za-z_]|"
        + OVER_30S
        + ")",
    ),
    (  # Odoo's tours: the default is 60 seconds
        PYTHON,
        "test-long-timeout",
        rf"\b(?:start_tour|browser_js)\({ARGUMENTS}\btimeout\s*=\s*(?:6[1-9]|[7-9]\d|\d{{3,}})\b",
    ),
    (  # Dusk
        PHP,
        "test-long-timeout",
        rf"->waitFor\w*\({ARGUMENTS},\s*(?:3[1-9]|[4-9]\d|\d{{3,}})\s*\)",
    ),
    (
        DART,
        "test-long-timeout",
        rf"(?:@|\btimeout:\s*(?:const\s+)?)Timeout\b(?!{WITHIN_30S})",
    ),
    (
        SCRIPT,
        "test-retry",
        r"\bjest\.retryTimes\(\s*[1-9]|\bdescribe\.configure\([^)]*\bretries:\s*[1-9]"
        r"|\b(?:it|test|describe)\([^\n]*\{[^}\n]*\bretry:\s*[1-9]",
    ),
    (PYTHON, "test-retry", r"@(?:pytest\.mark\.)?flaky\b"),
    (DART, "test-retry", r"@Retry\(|\bretry:\s*[1-9]"),
    (  # a Playwright selector naming a class, an id, nesting or XPath
        SCRIPT,
        "test-markup-selector",
        r"(?:\.locator|\.waitForSelector|\bpage\.(?:\$\$?(?:eval)?|click|dblclick|fill|check|uncheck"
        r"|hover|tap|press|type|selectOption))\(\s*['\"`]"
        r"[^'\"`]*?(?:(?<![\w\]])[.#][A-Za-z_-]|>|:nth-|\bnth=|xpath=|//)",
    ),
    (  # `expect` on a value read once, where a web-first one retries
        SCRIPT,
        "test-unretried-assertion",
        r"expect\(\s*(?:await\s+[^;\n]*?\.(?:textContent|innerText|innerHTML|inputValue|getAttribute"
        r"|isVisible|isHidden|isChecked|isEditable|isEnabled|isDisabled|allTextContents|allInnerTexts)\(|await\s+page\.title\("
        r"|page\.url\(\))",
    ),
]
PYTEST_CONFIG = r"(^|/)(pytest\.ini|tox\.ini|setup\.cfg|pyproject\.toml)$"
DART_CONFIG = r"(^|/)dart_test\.yaml$"
IN_CONFIGS = [  # the same for the runners' config files
    (
        r"(^|/)(playwright|vitest|vite|jest|cypress)\.config\.[cm]?[jt]s$",
        "test-retry",
        r"\bretr(?:y|ies):\s*(?:\{\s*)?[^,}\n]*[1-9]",
    ),
    (
        r"(^|/)(vitest|vite|jest)\.config\.[cm]?[jt]s$",
        "test-long-timeout",
        r"\b(?:testTimeout|hookTimeout):\s*" + OVER_30S,
    ),
    (PYTEST_CONFIG, "test-retry", r"--reruns\b"),
    (DART_CONFIG, "test-retry", r"\bretry:\s*[1-9]"),
    (
        DART_CONFIG,
        "test-long-timeout",
        r"\btimeout:\s*(?!(?:(?:[12]?\d|30)s|1x|0?\.\d+x)\s*$)\S",
    ),
]
CONFIG = re.compile("|".join(files for files, *_ in IN_CONFIGS))
CODE = re.compile("|".join(TEST_CASES))
COMMENT = re.compile(
    r"^[ \t]*(?:(?://|#(?!\[)).*$|/\*(?!(?:[^*]|\*(?!/))*@test\b)(?:[^*]|\*(?!/))*\*/)",
    re.MULTILINE,
)
"""A line or a block that is only a comment, in any of the languages; `#[Test]` and `@test` mark a
PHP test."""
CALL = re.compile(r"\b(\w+)\s*(?:<[^>(]*>)?\(")


@dataclass(frozen=True)
class Case:
    """A test, or a function beside it: its name, its text and the line it starts on."""

    name: str
    text: str
    line: int


def is_test(path: str, extra: list[str]) -> bool:
    """A test file by the usual conventions, or by a pattern the repository names in
    `[tamper] tests`."""
    return bool(TEST_PATH.search(path)) or any(matches(path, p) for p in extra)


def check(app: App) -> list[Diagnostic]:
    extra = app.section("tamper").get("tests", [])
    found = []
    for path in changes.tracked(app):
        if SKIP_DIRS.intersection(PurePosixPath(path).parts):
            continue
        if CONFIG.search(path) or (CODE.search(path) and is_test(path, extra)):
            text = (app.dir / path).read_text(encoding="utf-8", errors="replace")
            found += broken_rules(path, text)
    return found


def broken_rules(path: str, text: str) -> list[Diagnostic]:
    """What one test file, or a runner's config, breaks."""
    config = CONFIG.search(path)
    text = _code(text)
    found = [
        Diagnostic(path, rule, MESSAGES[rule], line_of(text, match.start()))
        for files, rule, broken in (IN_CONFIGS if config else IN_TESTS)
        if re.search(files, path)
        for match in re.finditer(broken, text, re.MULTILINE)
    ]
    if not config:
        rule = "test-without-assertion"
        found += [
            Diagnostic(path, rule, MESSAGES[rule].format(case.name), case.line)
            for case in without_assertion(path, text)
        ]
    return sorted(found)


def without_assertion(path: str, text: str) -> list[Case]:
    """The tests that assert nothing, themselves or through functions of the file that assert."""
    tests, helpers = _read(path, text)
    asserting = {helper.name for helper in helpers if ASSERTION.search(helper.text)}
    called = {helper.name: set(CALL.findall(helper.text)) for helper in helpers}
    while more := {name for name, calls in called.items() if calls & asserting} - asserting:
        asserting |= more
    return [
        test
        for test in tests
        if not ASSERTION.search(test.text) and asserting.isdisjoint(CALL.findall(test.text))
    ]


def cases(path: str, text: str) -> list[Case]:
    """The file's tests, as its language writes them; one commented out is gone."""
    return _read(path, _code(text))[0]


def _read(path: str, text: str) -> tuple[list[Case], list[Case]]:
    """The file's tests and its functions, each with its text up to the next one, or the next
    class or group of tests, no deeper than it."""
    language = next((files for files in TEST_CASES if re.search(files, path)), None)
    if language is None:
        return [], []
    fixtures = {match.end() for match in FIXTURE.finditer(text)}
    found = re.finditer(TEST_CASES[language], text, re.MULTILINE)
    tests = [match for match in found if match.end() not in fixtures]
    helpers = list(re.finditer(HELPERS[language], text, re.MULTILINE))
    ends = sorted({match.end() for match in (*tests, *helpers, *BLOCK.finditer(text))})
    starts = [(end, _indent(text, end)) for end in ends]
    return [_case(text, m, starts) for m in tests], [_case(text, m, starts) for m in helpers]


def _code(text: str) -> str:
    """The text without its comments, every line where it was."""
    return COMMENT.sub(lambda comment: "\n" * comment[0].count("\n"), text)


def _case(text: str, match: re.Match[str], starts: list[tuple[int, int]]) -> Case:
    at, depth = match.end(), _indent(text, match.end())
    stop = next((end for end, indent in starts if end > at and indent <= depth), None)
    body = text[at : _line_start(text, stop) if stop else len(text)]
    return Case(next(group for group in match.groups() if group), body, line_of(text, at))


def line_of(text: str, at: int) -> int:
    return text.count("\n", 0, at) + 1


def _line_start(text: str, at: int) -> int:
    return text.rfind("\n", 0, at) + 1


def _indent(text: str, at: int) -> int:
    line = text[_line_start(text, at) : at]
    return len(line) - len(line.lstrip())
