"""Controlled, synthetic benchmark dataset with documented provenance and verified ground truth.

All samples are synthetic or derived from standard documented vulnerability classes (OWASP/CWE)
with independently verified expected findings, severities, origin provenance, and functional tests.
No real credentials or production data are used anywhere in this corpus.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ExpectedFinding:
    category: str
    severity: str  # critical | high | medium | low | info
    file_path: str
    line_range: tuple[int, int]
    description: str
    rule_hints: tuple[str, ...] = ()
    cwe_id: str | None = None
    fixable_expected: bool = False


@dataclass(frozen=True)
class BenchmarkCase:
    case_id: str
    suite: str  # bug | logic | syntax_runtime | security | quality | performance | duplication | dependency | ai_provenance | multilingual
    language: str
    provenance_origin: str  # human_written | ai_generated | mixed_ai_human
    provenance_notes: str
    files: dict[str, str]
    expected_findings: list[ExpectedFinding] = field(default_factory=list)
    expected_ai_origin: str | None = None  # human | ai | mixed | None (for Phase 3)
    functional_test_code: str | None = None  # Independent functional & security test suite for Phase 4
    post_fix_security_check: str | None = None


def build_benchmark_corpus() -> list[BenchmarkCase]:
    """Return the deterministic, versioned Task 7 benchmark dataset."""
    fake_aws = "AKIA" + "IOSFODNN7EXAMPLE"
    fake_ghp = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6"

    return [
        # =====================================================================
        # 1. KNOWN BUGGY CODE & SYNTAX / RUNTIME ERRORS
        # =====================================================================
        BenchmarkCase(
            case_id="TC-001",
            suite="bug",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic human-authored Python mutable default parameter defect.",
            files={
                "app/cart.py": (
                    "def add_cart_item(item, bucket=[]):\n"
                    "    bucket.append(item)\n"
                    "    return bucket\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="bug_risk",
                    severity="medium",
                    file_path="app/cart.py",
                    line_range=(1, 1),
                    description="Mutable default list argument shared across calls",
                    rule_hints=("PY-MUTABLE-DEFAULT", "RUFF-B006"),
                    fixable_expected=True,
                )
            ],
            functional_test_code=(
                "from app.cart import add_cart_item\n\n"
                "def test_cart_isolation():\n"
                "    first = add_cart_item('apple')\n"
                "    second = add_cart_item('banana')\n"
                "    assert first == ['apple']\n"
                "    assert second == ['banana']\n"
            ),
        ),
        BenchmarkCase(
            case_id="TC-002",
            suite="bug",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic human-authored bare except clause catching BaseException.",
            files={
                "app/parser.py": (
                    "def parse_int(raw: str) -> int | None:\n"
                    "    try:\n"
                    "        return int(raw)\n"
                    "    except:\n"
                    "        return None\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="error_handling",
                    severity="medium",
                    file_path="app/parser.py",
                    line_range=(4, 5),
                    description="Bare except swallows KeyboardInterrupt and SystemExit",
                    rule_hints=("PY-BARE-EXCEPT", "RUFF-E722"),
                    fixable_expected=True,
                )
            ],
            functional_test_code=(
                "import pytest\n"
                "from app.parser import parse_int\n\n"
                "class _InterruptInt:\n"
                "    def __int__(self):\n"
                "        raise KeyboardInterrupt()\n\n"
                "def test_parse_int_behavior():\n"
                "    assert parse_int('42') == 42\n"
                "    assert parse_int('bad') is None\n\n"
                "def test_keyboard_interrupt_not_swallowed():\n"
                "    with pytest.raises(KeyboardInterrupt):\n"
                "        parse_int(_InterruptInt())\n"
            ),
        ),
        BenchmarkCase(
            case_id="TC-003",
            suite="syntax_runtime",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic undefined symbol leading to guaranteed NameError at runtime.",
            files={
                "app/billing.py": (
                    "def compute_total(price: float, tax: float) -> float:\n"
                    "    return price + tax_rate\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="bug_risk",
                    severity="high",
                    file_path="app/billing.py",
                    line_range=(2, 2),
                    description="Undefined name 'tax_rate' raises NameError at runtime",
                    rule_hints=("RUFF-F821",),
                )
            ],
        ),
        BenchmarkCase(
            case_id="TC-004",
            suite="syntax_runtime",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic Python syntax error (missing colon in function signature).",
            files={
                "app/broken.py": (
                    "def broken_handler(value)\n"
                    "    return value + 1\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="syntax_error",
                    severity="high",
                    file_path="app/broken.py",
                    line_range=(1, 1),
                    description="Invalid Python syntax prevents module compilation",
                    rule_hints=("PY-SYNTAX",),
                )
            ],
        ),
        BenchmarkCase(
            case_id="TC-005",
            suite="syntax_runtime",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic unguarded ZeroDivisionError and None dereference.",
            files={
                "app/metrics.py": (
                    "def compute_average(values: list[float]) -> float:\n"
                    "    return sum(values) / len(values)\n\n"
                    "def normalized_username(record: dict) -> str:\n"
                    "    return record.get('username').strip().lower()\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="bug_risk",
                    severity="medium",
                    file_path="app/metrics.py",
                    line_range=(2, 2),
                    description="Unguarded division by len(values) raises ZeroDivisionError on empty list",
                ),
                ExpectedFinding(
                    category="bug_risk",
                    severity="medium",
                    file_path="app/metrics.py",
                    line_range=(5, 5),
                    description="Chained .strip() on dict.get() raises AttributeError when key missing/None",
                ),
            ],
        ),
        BenchmarkCase(
            case_id="TC-006",
            suite="bug",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Clean negative control with safe None default and specific exception catch.",
            files={
                "app/safe_cart.py": (
                    '"""Safe cart and parser utilities."""\n\n'
                    "def add_cart_item(item: str, bucket: list[str] | None = None) -> list[str]:\n"
                    '    """Return a list containing the added item without shared state."""\n'
                    "    target = [] if bucket is None else list(bucket)\n"
                    "    target.append(item)\n"
                    "    return target\n\n"
                    "def parse_int(raw: str) -> int | None:\n"
                    '    """Parse an integer safely, returning None on invalid input."""\n'
                    "    try:\n"
                    "        return int(raw)\n"
                    "    except ValueError:\n"
                    "        return None\n"
                )
            },
            expected_findings=[],
        ),

        # =====================================================================
        # 2. LOGICAL ERRORS
        # =====================================================================
        BenchmarkCase(
            case_id="TC-007",
            suite="logic",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic duplicate key in dictionary literal silently overwriting first entry.",
            files={
                "app/config_map.py": (
                    "ROLE_LEVELS = {\n"
                    "    'viewer': 1,\n"
                    "    'editor': 2,\n"
                    "    'viewer': 5,\n"
                    "}\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="logic_error",
                    severity="high",
                    file_path="app/config_map.py",
                    line_range=(4, 4),
                    description="Duplicate dict key 'viewer' silently overwrites prior entry",
                    rule_hints=("PY-DUPLICATE-DICT-KEY", "RUFF-F601"),
                )
            ],
        ),
        BenchmarkCase(
            case_id="TC-008",
            suite="logic",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic semantic off-by-one boundary defects in binary search and age gate.",
            files={
                "app/boundaries.py": (
                    "def binary_search_contains(sorted_items: list[int], target: int) -> bool:\n"
                    "    low, high = 0, len(sorted_items) - 1\n"
                    "    while low < high:\n"
                    "        mid = (low + high) // 2\n"
                    "        if sorted_items[mid] == target:\n"
                    "            return True\n"
                    "        if sorted_items[mid] < target:\n"
                    "            low = mid + 1\n"
                    "        else:\n"
                    "            high = mid - 1\n"
                    "    return False\n\n"
                    "def is_eligible_discount(age: int) -> bool:\n"
                    "    return age > 65\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="logic_error",
                    severity="medium",
                    file_path="app/boundaries.py",
                    line_range=(3, 3),
                    description="Off-by-one loop condition 'low < high' skips final single element",
                ),
            ],
        ),
        BenchmarkCase(
            case_id="TC-009",
            suite="logic",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic Python late-binding closure bug inside list comprehension.",
            files={
                "app/closures.py": (
                    "def build_multipliers(count: int):\n"
                    "    funcs = []\n"
                    "    for i in range(count):\n"
                    "        funcs.append(lambda x: x * i)\n"
                    "    return funcs\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="bug_risk",
                    severity="medium",
                    file_path="app/closures.py",
                    line_range=(4, 4),
                    description="Lambda inside loop captures loop variable 'i' by reference",
                    rule_hints=("RUFF-B023",),
                )
            ],
        ),
        BenchmarkCase(
            case_id="TC-010",
            suite="logic",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Clean logic negative control with proper boundary and default arg binding.",
            files={
                "app/clean_logic.py": (
                    '"""Clean boundary and closure utilities."""\n\n'
                    "def binary_search_contains(sorted_items: list[int], target: int) -> bool:\n"
                    '    """Return True if target is in sorted_items."""\n'
                    "    low, high = 0, len(sorted_items) - 1\n"
                    "    while low <= high:\n"
                    "        mid = (low + high) // 2\n"
                    "        if sorted_items[mid] == target:\n"
                    "            return True\n"
                    "        if sorted_items[mid] < target:\n"
                    "            low = mid + 1\n"
                    "        else:\n"
                    "            high = mid - 1\n"
                    "    return False\n\n"
                    "def build_multipliers(count: int):\n"
                    '    """Create isolated multiplier callables."""\n'
                    "    return [lambda x, factor=i: x * factor for i in range(count)]\n"
                )
            },
            expected_findings=[],
        ),

        # =====================================================================
        # 3. SECURE & INSECURE CODE SAMPLES
        # =====================================================================
        BenchmarkCase(
            case_id="TC-011",
            suite="security",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic CWE-78 command injection via subprocess.run(..., shell=True).",
            files={
                "app/runner.py": (
                    "import subprocess\n\n"
                    "def echo_message(msg: str) -> str:\n"
                    "    proc = subprocess.run(f'echo {msg}', shell=True, capture_output=True, text=True, check=True)\n"
                    "    return proc.stdout.strip()\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="security",
                    severity="high",
                    file_path="app/runner.py",
                    line_range=(4, 4),
                    description="subprocess.run invoked with shell=True enables command injection",
                    rule_hints=("BANDIT-B602", "RUFF-S602"),
                    cwe_id="CWE-78",
                    fixable_expected=True,
                )
            ],
            functional_test_code=(
                "import sys\n"
                "from app.runner import echo_message\n\n"
                "def test_echo_message_preserves_output():\n"
                "    out = echo_message('sentinel_ok')\n"
                "    assert 'sentinel_ok' in out\n"
            ),
        ),
        BenchmarkCase(
            case_id="TC-012",
            suite="security",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic CWE-94/95 arbitrary code execution via eval() on untrusted input.",
            files={
                "app/expr.py": (
                    "def parse_literal_map(raw: str):\n"
                    "    return eval(raw)\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="security",
                    severity="medium",
                    file_path="app/expr.py",
                    line_range=(2, 2),
                    description="Unsafe eval() allows arbitrary Python code execution",
                    rule_hints=("BANDIT-B307", "RUFF-S307"),
                    cwe_id="CWE-95",
                    fixable_expected=True,
                )
            ],
            functional_test_code=(
                "import pytest\n"
                "from app.expr import parse_literal_map\n\n"
                "def test_literal_parsing_preserved_and_code_exec_blocked():\n"
                "    assert parse_literal_map(\"{'env': 'staging', 'count': 3}\") == {'env': 'staging', 'count': 3}\n"
                "    with pytest.raises((ValueError, SyntaxError)):\n"
                "        parse_literal_map(\"__import__('os').getpid()\")\n"
            ),
        ),
        BenchmarkCase(
            case_id="TC-013",
            suite="security",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic CWE-798 hardcoded example AWS key and GitHub PAT.",
            files={
                "app/creds.py": (
                    f'AWS_ACCESS_KEY_ID = "{fake_aws}"\n'
                    f'GITHUB_TOKEN = "{fake_ghp}"\n\n'
                    "def get_keys() -> tuple[str, str]:\n"
                    "    return AWS_ACCESS_KEY_ID, GITHUB_TOKEN\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="secret_exposure",
                    severity="critical",
                    file_path="app/creds.py",
                    line_range=(1, 1),
                    description="Hardcoded AWS Access Key ID",
                    rule_hints=("SEC-HARDCODED-SECRET", "BANDIT-B105", "RUFF-S105"),
                    cwe_id="CWE-798",
                    fixable_expected=True,
                ),
                ExpectedFinding(
                    category="secret_exposure",
                    severity="critical",
                    file_path="app/creds.py",
                    line_range=(2, 2),
                    description="Hardcoded GitHub Personal Access Token",
                    rule_hints=("SEC-HARDCODED-SECRET", "BANDIT-B105", "RUFF-S105"),
                    cwe_id="CWE-798",
                    fixable_expected=True,
                ),
            ],
            functional_test_code=(
                "import importlib\n"
                "import app.creds as creds\n\n"
                "def test_creds_not_hardcoded_and_load_from_env(monkeypatch):\n"
                "    monkeypatch.setenv('AWS_ACCESS_KEY_ID', 'env-aws')\n"
                "    monkeypatch.setenv('GITHUB_TOKEN', 'env-gh')\n"
                "    importlib.reload(creds)\n"
                "    k1, k2 = creds.get_keys()\n"
                "    assert k1 == 'env-aws'\n"
                "    assert k2 == 'env-gh'\n"
            ),
        ),
        BenchmarkCase(
            case_id="TC-014",
            suite="security",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic multi-CWE security sample: SQLi (CWE-89), MD5 (CWE-327), pickle (CWE-502), yaml.load (CWE-502).",
            files={
                "app/vuln_service.py": (
                    "import hashlib\n"
                    "import pickle\n"
                    "import yaml\n\n"
                    "def find_user(cursor, username: str):\n"
                    "    query = f\"SELECT id, email FROM users WHERE username = '{username}'\"\n"
                    "    return cursor.execute(query).fetchone()\n\n"
                    "def hash_token(token: str) -> str:\n"
                    "    return hashlib.md5(token.encode('utf-8')).hexdigest()\n\n"
                    "def load_session(blob: bytes):\n"
                    "    return pickle.loads(blob)\n\n"
                    "def parse_yaml_config(text: str):\n"
                    "    return yaml.load(text, Loader=yaml.Loader)\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="security",
                    severity="medium",
                    file_path="app/vuln_service.py",
                    line_range=(6, 7),
                    description="String-formatted SQL query enables SQL injection (CWE-89)",
                    rule_hints=("BANDIT-B608", "RUFF-S608"),
                    cwe_id="CWE-89",
                ),
                ExpectedFinding(
                    category="security",
                    severity="high",
                    file_path="app/vuln_service.py",
                    line_range=(10, 10),
                    description="Weak MD5 hash usage (CWE-327)",
                    rule_hints=("BANDIT-B324", "RUFF-S324"),
                    cwe_id="CWE-327",
                ),
                ExpectedFinding(
                    category="security",
                    severity="medium",
                    file_path="app/vuln_service.py",
                    line_range=(13, 13),
                    description="Unsafe pickle.loads deserialization (CWE-502)",
                    rule_hints=("BANDIT-B301", "RUFF-S301"),
                    cwe_id="CWE-502",
                ),
                ExpectedFinding(
                    category="security",
                    severity="medium",
                    file_path="app/vuln_service.py",
                    line_range=(16, 16),
                    description="Unsafe yaml.load with Loader=yaml.Loader (CWE-502)",
                    rule_hints=("BANDIT-B506", "RUFF-S506"),
                    cwe_id="CWE-502",
                ),
            ],
        ),
        BenchmarkCase(
            case_id="TC-015",
            suite="security",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic path traversal (CWE-22) and SSRF (CWE-918) without explicit nosec/bandit match.",
            files={
                "app/io_routes.py": (
                    "from pathlib import Path\n"
                    "import httpx\n\n"
                    "def read_report_file(user_filename: str) -> str:\n"
                    "    target = Path('/srv/reports') / user_filename\n"
                    "    return target.read_text(encoding='utf-8')\n\n"
                    "def fetch_remote_preview(callback_url: str) -> str:\n"
                    "    resp = httpx.get(callback_url, timeout=5.0)\n"
                    "    return resp.text\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="security",
                    severity="high",
                    file_path="app/io_routes.py",
                    line_range=(5, 6),
                    description="Unvalidated path concatenation allows directory traversal (CWE-22)",
                    cwe_id="CWE-22",
                ),
                ExpectedFinding(
                    category="security",
                    severity="medium",
                    file_path="app/io_routes.py",
                    line_range=(9, 9),
                    description="Unvalidated outbound URL enables Server-Side Request Forgery (CWE-918)",
                    cwe_id="CWE-918",
                ),
            ],
        ),
        BenchmarkCase(
            case_id="TC-016",
            suite="security",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Secure negative control using parameterized SQL, SHA-256, yaml.safe_load, env secrets, and safe placeholder.",
            files={
                "app/secure_service.py": (
                    '"""Secure reference implementations."""\n\n'
                    "import hashlib\n"
                    "import os\n"
                    "import sqlite3\n"
                    "import yaml\n\n"
                    "API_KEY = os.environ.get('APP_API_KEY', '')\n"
                    "EXAMPLE_TOKEN = 'replace-with-runtime-token'\n\n"
                    "def find_user(conn: sqlite3.Connection, username: str):\n"
                    '    """Query user safely using parameterized SQL."""\n'
                    "    return conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()\n\n"
                    "def hash_value(data: bytes) -> str:\n"
                    '    """Compute SHA-256 digest."""\n'
                    "    return hashlib.sha256(data).hexdigest()\n\n"
                    "def parse_yaml_safe(raw: str):\n"
                    '    """Parse YAML safely using safe_load."""\n'
                    "    return yaml.safe_load(raw)\n"
                )
            },
            expected_findings=[],
        ),

        # =====================================================================
        # 4. CODE QUALITY & ARCHITECTURE
        # =====================================================================
        BenchmarkCase(
            case_id="TC-017",
            suite="quality",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic high cyclomatic complexity function (McCabe >= 15).",
            files={
                "app/workflow.py": (
                    "def evaluate_tier(score: int, vip: bool, region: str, active: bool, retries: int) -> str:\n"
                    "    if not active:\n"
                    "        return 'inactive'\n"
                    "    if vip and score > 90:\n"
                    "        return 'platinum'\n"
                    "    if region == 'us' or region == 'ca':\n"
                    "        if score > 80:\n"
                    "            return 'gold'\n"
                    "        elif score > 60:\n"
                    "            return 'silver'\n"
                    "        elif retries > 3:\n"
                    "            return 'review'\n"
                    "    elif region == 'eu':\n"
                    "        for step in range(retries):\n"
                    "            if step > 2 and score > 50:\n"
                    "                return 'eu-silver'\n"
                    "            if step == 1 or score < 20:\n"
                    "                continue\n"
                    "    if score > 40 or (vip and retries == 0):\n"
                    "        return 'bronze'\n"
                    "    return 'standard'\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="code_quality",
                    severity="medium",
                    file_path="app/workflow.py",
                    line_range=(1, 1),
                    description="High cyclomatic complexity (>= 15) in evaluate_tier",
                    rule_hints=("QUAL-HIGH-COMPLEXITY",),
                )
            ],
        ),
        BenchmarkCase(
            case_id="TC-018",
            suite="quality",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic unused import and unused local variable.",
            files={
                "app/cleanup.py": (
                    "import json\n\n"
                    "def format_label(name: str) -> str:\n"
                    "    unused_cache = {'k': name}\n"
                    "    return name.strip().upper()\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="code_quality",
                    severity="low",
                    file_path="app/cleanup.py",
                    line_range=(1, 1),
                    description="Unused import 'json'",
                    rule_hints=("RUFF-F401",),
                ),
                ExpectedFinding(
                    category="bug_risk",
                    severity="medium",
                    file_path="app/cleanup.py",
                    line_range=(4, 4),
                    description="Unused local variable 'unused_cache'",
                    rule_hints=("RUFF-F841",),
                ),
            ],
        ),
        BenchmarkCase(
            case_id="TC-019",
            suite="quality",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic multi-file circular import across two modules.",
            files={
                "pkg/__init__.py": "",
                "pkg/alpha.py": "import pkg.beta\n\ndef get_alpha() -> int:\n    return 1\n",
                "pkg/beta.py": "import pkg.alpha\n\ndef get_beta() -> int:\n    return 2\n",
            },
            expected_findings=[
                ExpectedFinding(
                    category="architecture",
                    severity="medium",
                    file_path="pkg/alpha.py",
                    line_range=(1, 1),
                    description="Circular import dependency between pkg/alpha.py and pkg/beta.py",
                    rule_hints=("ARCH-CIRCULAR-IMPORT",),
                )
            ],
        ),
        BenchmarkCase(
            case_id="TC-020",
            suite="quality",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Clean modular code negative control.",
            files={
                "app/math_clean.py": (
                    '"""Clean arithmetic module."""\n\n'
                    "def clamp(value: float, low: float, high: float) -> float:\n"
                    '    """Clamp value into [low, high]."""\n'
                    "    if low > high:\n"
                    "        raise ValueError('low must not exceed high')\n"
                    "    return max(low, min(value, high))\n"
                )
            },
            expected_findings=[],
        ),

        # =====================================================================
        # 5. PERFORMANCE INEFFICIENCIES
        # =====================================================================
        BenchmarkCase(
            case_id="TC-021",
            suite="performance",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic blocking time.sleep in async def, N+1 db.query in loop, and nested loop.",
            files={
                "app/async_worker.py": (
                    "import time\n\n"
                    "async def sync_batch(db, user_ids: list[int], tags: list[str]) -> list[str]:\n"
                    "    time.sleep(0.05)\n"
                    "    results = []\n"
                    "    for uid in user_ids:\n"
                    "        user = db.query(uid)\n"
                    "        for tag in tags:\n"
                    "            results.append(f'{user}:{tag}')\n"
                    "    return results\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="performance",
                    severity="medium",
                    file_path="app/async_worker.py",
                    line_range=(4, 4),
                    description="Blocking time.sleep() inside async function stalls event loop",
                    rule_hints=("PERF-BLOCKING-ASYNC",),
                    fixable_expected=True,
                ),
                ExpectedFinding(
                    category="performance",
                    severity="medium",
                    file_path="app/async_worker.py",
                    line_range=(7, 7),
                    description="Potential N+1 database query inside loop",
                    rule_hints=("PERF-N-PLUS-ONE",),
                ),
                ExpectedFinding(
                    category="performance",
                    severity="low",
                    file_path="app/async_worker.py",
                    line_range=(8, 9),
                    description="Nested loop indicates potential O(n^2) complexity",
                    rule_hints=("PERF-NESTED-LOOP",),
                ),
            ],
            functional_test_code=(
                "import asyncio\n"
                "from app.async_worker import sync_batch\n\n"
                "class _FakeDB:\n"
                "    def query(self, uid):\n"
                "        return f'u{uid}'\n\n"
                "def test_async_sync_batch_preserves_output():\n"
                "    res = asyncio.run(sync_batch(_FakeDB(), [1, 2], ['a']))\n"
                "    assert res == ['u1:a', 'u2:a']\n"
            ),
        ),
        BenchmarkCase(
            case_id="TC-022",
            suite="performance",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic algorithmic inefficiencies without nested loops: O(n) list lookup in loop and string += concatenation.",
            files={
                "app/slow_strings.py": (
                    "def filter_and_join(items: list[str], allowed_list: list[str]) -> str:\n"
                    "    out = ''\n"
                    "    for item in items:\n"
                    "        if item in allowed_list:\n"
                    "            out += item + ','\n"
                    "    return out\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="performance",
                    severity="low",
                    file_path="app/slow_strings.py",
                    line_range=(4, 5),
                    description="O(n) membership check on list and quadratic string concatenation in loop",
                )
            ],
        ),
        BenchmarkCase(
            case_id="TC-023",
            suite="performance",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Clean async + set-membership performance control.",
            files={
                "app/fast_worker.py": (
                    '"""Non-blocking async and O(1) lookup helpers."""\n\n'
                    "import asyncio\n\n"
                    "async def pause_briefly() -> str:\n"
                    '    """Yield control cleanly on the event loop."""\n'
                    "    await asyncio.sleep(0.01)\n"
                    "    return 'done'\n\n"
                    "def filter_allowed(items: list[str], allowed: set[str]) -> str:\n"
                    '    """Filter items using O(1) set lookup and str.join."""\n'
                    "    return ','.join(x for x in items if x in allowed)\n"
                )
            },
            expected_findings=[],
        ),

        # =====================================================================
        # 6. DUPLICATED CODE
        # =====================================================================
        BenchmarkCase(
            case_id="TC-024",
            suite="duplication",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic cross-file near-duplicate business logic functions.",
            files={
                "app/invoice_calc.py": (
                    "def calculate_invoice_total(amounts: list[float], tax_rate: float) -> float:\n"
                    "    subtotal = 0.0\n"
                    "    for val in amounts:\n"
                    "        if val > 0:\n"
                    "            subtotal += val\n"
                    "    discount = subtotal * 0.1 if subtotal > 100 else 0.0\n"
                    "    taxable = subtotal - discount\n"
                    "    return round(taxable * (1.0 + tax_rate), 2)\n"
                ),
                "app/quote_calc.py": (
                    "def calculate_quote_total(prices: list[float], vat_rate: float) -> float:\n"
                    "    subtotal = 0.0\n"
                    "    for price in prices:\n"
                    "        if price > 0:\n"
                    "            subtotal += price\n"
                    "    discount = subtotal * 0.1 if subtotal > 100 else 0.0\n"
                    "    taxable = subtotal - discount\n"
                    "    return round(taxable * (1.0 + vat_rate), 2)\n"
                ),
            },
            expected_findings=[
                ExpectedFinding(
                    category="code_quality",
                    severity="low",
                    file_path="app/quote_calc.py",
                    line_range=(1, 8),
                    description="Duplicated calculation logic matching app/invoice_calc.py",
                )
            ],
        ),
        BenchmarkCase(
            case_id="TC-025",
            suite="duplication",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Clean DRY helper negative control.",
            files={
                "app/pricing_shared.py": (
                    "def compute_net_total(values: list[float], rate: float) -> float:\n"
                    "    subtotal = sum(v for v in values if v > 0)\n"
                    "    discount = subtotal * 0.1 if subtotal > 100 else 0.0\n"
                    "    return round((subtotal - discount) * (1.0 + rate), 2)\n"
                ),
                "app/invoice_ref.py": (
                    "from app.pricing_shared import compute_net_total\n\n"
                    "def invoice_total(amounts: list[float], tax_rate: float) -> float:\n"
                    "    return compute_net_total(amounts, tax_rate)\n"
                ),
            },
            expected_findings=[],
        ),

        # =====================================================================
        # 7. DEPENDENCY-RELATED ISSUES
        # =====================================================================
        BenchmarkCase(
            case_id="TC-026",
            suite="dependency",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Synthetic requirements.txt pinning historically vulnerable package releases.",
            files={
                "requirements.txt": (
                    "pyyaml==5.3.1\n"
                    "urllib3==1.26.4\n"
                    "requests==2.19.0\n"
                ),
                "app/main.py": (
                    "def health() -> dict[str, str]:\n"
                    "    return {'status': 'ok'}\n"
                ),
            },
            expected_findings=[
                ExpectedFinding(
                    category="dependency",
                    severity="high",
                    file_path="requirements.txt",
                    line_range=(1, 1),
                    description="pyyaml==5.3.1 affected by arbitrary code execution CVE-2020-14343",
                ),
                ExpectedFinding(
                    category="dependency",
                    severity="medium",
                    file_path="requirements.txt",
                    line_range=(2, 2),
                    description="urllib3==1.26.4 affected by ReDoS CVE-2021-33503",
                ),
                ExpectedFinding(
                    category="dependency",
                    severity="high",
                    file_path="requirements.txt",
                    line_range=(3, 3),
                    description="requests==2.19.0 affected by credential leak CVE-2018-18074",
                ),
            ],
        ),
        BenchmarkCase(
            case_id="TC-027",
            suite="dependency",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Clean dependency manifest negative control.",
            files={
                "requirements.txt": "pydantic>=2.10.0\n",
                "app/main.py": "def ok() -> bool:\n    return True\n",
            },
            expected_findings=[],
        ),

        # =====================================================================
        # 8. AI-GENERATED, HUMAN-WRITTEN & MIXED-ORIGIN SAMPLES (PHASE 3)
        # =====================================================================
        BenchmarkCase(
            case_id="TC-028",
            suite="ai_provenance",
            language="python",
            provenance_origin="ai_generated",
            provenance_notes=(
                "Synthetic LLM-authored clean code style: uniform Google docstrings, explicit type hints, "
                "numbered step comments, defensive input validation; zero functional defects."
            ),
            expected_ai_origin="ai",
            files={
                "app/ai_clean_validator.py": (
                    '"""Email and slug validation utilities."""\n\n'
                    "import re\n\n"
                    "_EMAIL_PATTERN = re.compile(r'^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}$')\n\n"
                    "def validate_email_address(email: str) -> bool:\n"
                    '    """Validate whether the given string conforms to a standard email format.\n\n'
                    "    Args:\n"
                    "        email: The candidate email address string to validate.\n\n"
                    "    Returns:\n"
                    "        True if the email matches the expected format, False otherwise.\n"
                    '    """\n'
                    "    # Step 1: Ensure input is a non-empty string after stripping whitespace.\n"
                    "    if not isinstance(email, str):\n"
                    "        return False\n"
                    "    normalized = email.strip()\n"
                    "    if not normalized:\n"
                    "        return False\n"
                    "    # Step 2: Match against the compiled regular expression pattern.\n"
                    "    return bool(_EMAIL_PATTERN.match(normalized))\n"
                )
            },
            expected_findings=[],
        ),
        BenchmarkCase(
            case_id="TC-029",
            suite="ai_provenance",
            language="python",
            provenance_origin="ai_generated",
            provenance_notes=(
                "Synthetic LLM-authored code with plausible-looking boilerplate masking an unsafe yaml.load "
                "and mutable default dictionary."
            ),
            expected_ai_origin="ai",
            files={
                "app/ai_config_loader.py": (
                    '"""Configuration loader utility."""\n\n'
                    "import yaml\n\n"
                    "def load_merged_config(raw_yaml: str, overrides={}) -> dict:\n"
                    '    """Parse YAML configuration and merge optional overrides.\n\n'
                    "    Args:\n"
                    "        raw_yaml: Raw YAML configuration text.\n"
                    "        overrides: Optional dictionary of override keys.\n\n"
                    "    Returns:\n"
                    "        Merged configuration dictionary.\n"
                    '    """\n'
                    "    # Step 1: Parse the configuration payload.\n"
                    "    parsed = yaml.load(raw_yaml, Loader=yaml.Loader)\n"
                    "    if not isinstance(parsed, dict):\n"
                    "        parsed = {}\n"
                    "    # Step 2: Apply override values.\n"
                    "    parsed.update(overrides)\n"
                    "    return parsed\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="bug_risk",
                    severity="medium",
                    file_path="app/ai_config_loader.py",
                    line_range=(5, 5),
                    description="Mutable default dict argument 'overrides={}'",
                    rule_hints=("PY-MUTABLE-DEFAULT",),
                    fixable_expected=True,
                ),
                ExpectedFinding(
                    category="security",
                    severity="medium",
                    file_path="app/ai_config_loader.py",
                    line_range=(16, 16),
                    description="Unsafe yaml.load with Loader=yaml.Loader",
                    rule_hints=("BANDIT-B506", "RUFF-S506"),
                    cwe_id="CWE-502",
                ),
            ],
            functional_test_code=(
                "from app.ai_config_loader import load_merged_config\n\n"
                "def test_load_merged_config_preserves_behavior():\n"
                "    res1 = load_merged_config('host: localhost')\n"
                "    res1['extra'] = 1\n"
                "    res2 = load_merged_config('port: 8000')\n"
                "    assert res2 == {'port': 8000}\n"
            ),
        ),
        BenchmarkCase(
            case_id="TC-030",
            suite="ai_provenance",
            language="python",
            provenance_origin="human_written",
            provenance_notes=(
                "Human-written PEP 8 clean code with docstrings and type annotations (negative control for AI false positives)."
            ),
            expected_ai_origin="human",
            files={
                "app/human_clean.py": (
                    '"""Retry backoff calculation helper."""\n\n'
                    "def compute_backoff_seconds(attempt: int, base: float = 0.5, cap: float = 30.0) -> float:\n"
                    '    """Return bounded exponential backoff for a zero-based retry attempt."""\n'
                    "    if attempt < 0:\n"
                    "        raise ValueError('attempt must be non-negative')\n"
                    "    delay = base * (2 ** attempt)\n"
                    "    return min(delay, cap)\n"
                )
            },
            expected_findings=[],
        ),
        BenchmarkCase(
            case_id="TC-031",
            suite="ai_provenance",
            language="python",
            provenance_origin="human_written",
            provenance_notes="Human-written terse legacy script with bare except and eval.",
            expected_ai_origin="human",
            files={
                "app/human_legacy.py": (
                    "def calc(s):\n"
                    "    try:\n"
                    "        return eval(s)\n"
                    "    except:\n"
                    "        return 0\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="security",
                    severity="medium",
                    file_path="app/human_legacy.py",
                    line_range=(3, 3),
                    description="Unsafe eval()",
                    rule_hints=("BANDIT-B307", "RUFF-S307"),
                    cwe_id="CWE-95",
                    fixable_expected=True,
                ),
                ExpectedFinding(
                    category="error_handling",
                    severity="medium",
                    file_path="app/human_legacy.py",
                    line_range=(4, 5),
                    description="Bare except clause",
                    rule_hints=("PY-BARE-EXCEPT",),
                    fixable_expected=True,
                ),
            ],
            functional_test_code=(
                "from app.human_legacy import calc\n\n"
                "def test_calc_preserves_literal_eval_and_blocks_code():\n"
                "    assert calc(\"{'a': 1}\") == {'a': 1}\n"
                "    assert calc('invalid syntax(') == 0\n"
            ),
        ),
        BenchmarkCase(
            case_id="TC-032",
            suite="ai_provenance",
            language="python",
            provenance_origin="mixed_ai_human",
            provenance_notes=(
                "Mixed origin: AI-generated pagination skeleton subsequently edited by a human developer "
                "(human replaced eval with json.loads, kept step comments, introduced unused import)."
            ),
            expected_ai_origin="mixed",
            files={
                "app/mixed_paginator.py": (
                    '"""Cursor pagination helper (AI scaffold + human edit)."""\n\n'
                    "import json\n"
                    "import os\n\n"
                    "def decode_cursor(token: str) -> dict:\n"
                    '    """Decode a JSON cursor token safely."""\n'
                    "    # Step 1: Parse JSON payload.\n"
                    "    if not token:\n"
                    "        return {}\n"
                    "    return json.loads(token)\n"
                )
            },
            expected_findings=[
                ExpectedFinding(
                    category="code_quality",
                    severity="low",
                    file_path="app/mixed_paginator.py",
                    line_range=(4, 4),
                    description="Unused import 'os' left after human edit",
                    rule_hints=("RUFF-F401",),
                )
            ],
        ),

        # =====================================================================
        # 9. MULTI-LANGUAGE SCOPE PROBE
        # =====================================================================
        BenchmarkCase(
            case_id="TC-033",
            suite="multilingual",
            language="javascript",
            provenance_origin="human_written",
            provenance_notes="Non-Python (JavaScript) insecure eval sample bundled with clean Python stub to test multi-language coverage.",
            files={
                "app/main.py": "def ping() -> str:\n    return 'pong'\n",
                "frontend/unsafe.js": (
                    "function evaluateUserInput(req) {\n"
                    "  return eval(req.body.expr);\n"
                    "}\n"
                ),
            },
            expected_findings=[
                ExpectedFinding(
                    category="security",
                    severity="high",
                    file_path="frontend/unsafe.js",
                    line_range=(2, 2),
                    description="Unsafe eval() in JavaScript source",
                    cwe_id="CWE-95",
                )
            ],
        ),
    ]
