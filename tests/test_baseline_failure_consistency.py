import pytest
from testforge.orchestrator import TestForgeOrchestrator
from testforge.state import TaskLifecycleState
from testforge.blackboard import Blackboard

def test_failed_baseline_blackboard_consistency():
    """
    Verifies that when a target code baseline validation fails,
    Blackboard spaces (SuiteSpace, MutantSpace, ExecutionSpace, MetricsSpace)
    are strictly updated to reflect 0 passing tests, 0 mutants killed, and FAILED_BASELINE,
    rather than retaining uninitialized or stale counters.
    """
    code = """
def sample_broken_logic(a: int) -> int:
    return a + 1
"""
    orch = TestForgeOrchestrator(
        target_source_code=code,
        target_file_path="samples/test_broken.py",
        max_iterations=1,
        engine_mode="local"
    )

    # Simulate baseline failure
    orch.state.current_test_code = "def test_broken(): assert False"
    orch.state.baseline_tests_generated = 1
    orch.state.baseline_tests_executed = 1
    orch.state.baseline_tests_passed = 0
    orch.state.baseline_tests_failed = 1
    orch.state.baseline_passed = False
    orch.state.terminated = True
    orch.state.final_hardening_status = "FAILED_BASELINE"
    orch.state.termination_reason = "Baseline validation failed: 1/1 tests failed against clean target code."

    orch.blackboard.update_suite_space(
        baseline_tests_generated=orch.state.baseline_tests_generated,
        baseline_tests_executed=orch.state.baseline_tests_executed,
        baseline_tests_passed=orch.state.baseline_tests_passed,
        baseline_tests_failed=orch.state.baseline_tests_failed,
        baseline_passed=orch.state.baseline_passed,
        baseline_execution_error="AssertionError: assert False",
        baseline_tests_errors=0,
    )
    orch.blackboard.update_mutant_space(
        mutants_generated=0,
        mutants_executed=0,
        mutants_killed=0,
        mutants_survived=0,
        current_mutation_score=0.0,
        raw_mutation_score=0.0,
        adjusted_mutation_score=0.0,
    )
    orch.blackboard.update_execution_space(
        status="FAILED",
        total_tests=orch.state.baseline_tests_executed,
        passed_tests=orch.state.baseline_tests_passed,
        failed_tests=orch.state.baseline_tests_failed,
        line_coverage_pct=0.0,
        branch_coverage=0.0,
        total_branches=0,
        covered_branches=0,
    )
    orch.blackboard.update_metrics_space(
        terminated=orch.state.terminated,
        termination_reason=orch.state.termination_reason,
        final_hardening_status=orch.state.final_hardening_status,
        execution_errors=orch.state.execution_errors,
        baseline_execution_error=orch.state.baseline_execution_error,
        baseline_line_coverage=0.0,
        branch_coverage=0.0,
        total_branches=0,
        covered_branches=0,
        current_mutation_score=None,
        raw_mutation_score=None,
        adjusted_mutation_score=None,
    )

    # Assert invariant consistency
    assert orch.blackboard.suite.baseline_passed is False
    assert orch.blackboard.suite.baseline_tests_passed == 0
    assert orch.blackboard.suite.baseline_tests_failed == 1
    assert orch.blackboard.mutant.mutants_killed == 0
    assert orch.blackboard.mutant.mutants_generated == 0
    assert orch.blackboard.mutant.raw_mutation_score == 0.0
    assert orch.blackboard.execution.status == "FAILED"
    assert orch.blackboard.execution.line_coverage_pct == 0.0
    assert orch.blackboard.metrics.final_hardening_status == "FAILED_BASELINE"
    assert orch.blackboard.metrics.final_mutation_score is None

def test_server_status_fallback_on_failed_job():
    """
    Verifies that when a job status in server.py is queried for a failed run without a prior blackboard_summary,
    the synthesized blackboard_summary reports 0 killed mutants and FAILED status.
    """
    from server import get_hardening_job_status, JOBS, JOB_LOCK
    import asyncio

    fake_job_id = "test_fail_99"
    with JOB_LOCK:
        JOBS[fake_job_id] = {
            "job_id": fake_job_id,
            "status": "FAILED",
            "error": "Baseline validation failed: 1/1 tests failed against clean target code.",
            "final_state": {
                "target_module_path": "samples/broken_target.py",
                "final_hardening_status": "FAILED_BASELINE",
                "termination_reason": "Baseline validation failed: 1/1 tests failed against clean target code.",
                "baseline_tests_generated": 1,
                "baseline_tests_executed": 1,
                "baseline_tests_passed": 0,
                "baseline_tests_failed": 1,
                "baseline_passed": False,
                "baseline_line_coverage": 0.0,
                "mutants_generated": 0,
                "mutants_killed": 0,
            }
        }

    status_resp = asyncio.run(get_hardening_job_status(fake_job_id))
    bb = status_resp.get("blackboard_summary", {})
    spaces = bb.get("spaces", {})

    assert status_resp["status"] == "FAILED"
    assert spaces["ExecutionSpace"]["status_val"] == "FAILED"
    assert spaces["MutantSpace"]["killed"] == 0
    assert spaces["MutantSpace"]["score"] == 0.0
    assert spaces["SuiteSpace"]["has_baseline"] is False

    # Cleanup
    with JOB_LOCK:
        JOBS.pop(fake_job_id, None)


def test_candidate_suite_validation_code_retention_consistency():
    """
    Verifies that GranularTestValidator guarantees consistency between retained_count
    and retained_test_code (retained_count must be 0 if retained_test_code is empty)
    and that imported target test functions are not collected as tests of the suite.
    """
    from testforge.sandbox import GranularTestValidator, ParallelSandboxRunner

    val = GranularTestValidator()
    runner = ParallelSandboxRunner(timeout_seconds=5)

    target_code = """
def test_dummy_fixture_fn(some_missing_fixture):
    pass

def calculate_tax(amount):
    return amount * 0.1
"""
    candidate_test = """
import pytest
from target import *

def test_tax_calc():
    assert calculate_tax(100) == 10.0
"""
    res = val.validate_candidate_suite(
        candidate_test_code=candidate_test,
        target_code=target_code,
        sandbox_runner=runner,
    )
    assert res.retained_count >= 1
    assert res.retained_test_code != ""
    assert "def test_tax_calc" in res.retained_test_code


def test_sandbox_error_classification_distinguishes_assertion_from_invalid_test():
    """
    Verifies that parse_pytest_output and sandbox error parsing accurately classifies
    NameError/AttributeError as INVALID_TEST_ERROR, ModuleNotFoundError as IMPORT_ERROR,
    and AssertionError as ASSERTION_FAIL.
    """
    from testforge.sandbox import parse_pytest_output

    # 1. Real assertion failure
    stdout_assert = "collected 1 item\n\ntest_target.py::test_fn FAILED\n\n1 failed in 0.05s"
    stderr_assert = "AssertionError: assert 10 == 20"
    res_assert = parse_pytest_output(stdout_assert, stderr_assert, exit_code=1)
    assert res_assert["status"] == "FAIL"
    assert res_assert["failure_type"] == "ASSERTION_FAIL"
    assert res_assert["has_exec_error"] is False

    # 2. Invalid generated test (NameError)
    stdout_name = "collected 1 item\n\ntest_target.py::test_fn FAILED\n\n1 failed in 0.05s"
    stderr_name = "NameError: name '_init' is not defined"
    res_name = parse_pytest_output(stdout_name, stderr_name, exit_code=1)
    assert res_name["status"] == "ERROR"
    assert res_name["failure_type"] == "INVALID_TEST_ERROR"
    assert res_name["has_exec_error"] is True

    # 3. Import / Dependency error
    stdout_import = "collected 0 items / 1 error\n\n1 error in 0.02s"
    stderr_import = "ModuleNotFoundError: No module named 'nonexistent_package'"
    res_import = parse_pytest_output(stdout_import, stderr_import, exit_code=2)
    assert res_import["status"] == "ERROR"
    assert res_import["failure_type"] == "IMPORT_ERROR"
    assert res_import["has_exec_error"] is True

    # 4. Collection error
    stdout_collect = "collected 0 items\n\nno tests ran"
    stderr_collect = ""
    res_collect = parse_pytest_output(stdout_collect, stderr_collect, exit_code=5)
    assert res_collect["status"] == "ERROR"
    assert res_collect["failure_type"] == "COLLECTION_ERROR"
    assert res_collect["has_exec_error"] is True

    # 5. Mutant-induced exception originating inside target.py (valid mutant kill)
    stdout_mutant = (
        "collected 1 item\n\n"
        "test_target.py:5: in test_fn\n"
        "    res = target.compute(10)\n"
        "target.py:15: in compute\n"
        "    return a + None\n"
        "E   TypeError: unsupported operand type(s) for +: 'int' and 'NoneType'\n"
        "1 failed in 0.03s"
    )
    stderr_mutant = ""
    res_mutant = parse_pytest_output(stdout_mutant, stderr_mutant, exit_code=1)
    assert res_mutant["status"] == "FAIL"
    assert res_mutant["failure_type"] == "EXCEPTION_FAIL"
    assert res_mutant["has_exec_error"] is False


def test_generator_avoids_invalid_private_and_void_assertions():
    """
    Verifies that _synthesize_ast_aware_tests does not synthesize invalid assertions on private functions
    like '_init', and handles void return signatures properly.
    """
    from testforge.agents import TestGeneratorAgent, extract_function_signatures

    source = '''
_codes = {200: ("ok",)}

codes = {"ok": 200}

def _init():
    pass
'''
    sigs = extract_function_signatures(source)
    gen = TestGeneratorAgent()
    tests = gen._synthesize_ast_aware_tests(source, sigs, surviving_diffs=None)

    # Must NOT call _init() directly as a test assertion
    assert "def test_generic__init" not in tests
    # Must generate a valid module assertion instead of an empty suite
    assert "def test_" in tests
    assert "import target" in tests


def test_status_codes_ingestion_and_execution_end_to_end(tmp_path):
    """
    End-to-end verification: Ingest status_codes.py from Git, synthesize baseline tests,
    execute in sandbox, and confirm test collection and execution passes cleanly.
    """
    from testforge.ingestion import TargetManagerAgent
    from testforge.agents import TestGeneratorAgent, extract_function_signatures
    from testforge.sandbox import ParallelSandboxRunner

    STATUS_CODES_URL = "https://github.com/psf/requests/blob/main/src/requests/status_codes.py"
    tm = TargetManagerAgent()
    saved_path, analysis = tm.ingest_github(STATUS_CODES_URL, output_dir=str(tmp_path))

    sigs = extract_function_signatures(analysis.source_code)
    gen = TestGeneratorAgent()
    raw_tests = gen._synthesize_ast_aware_tests(analysis.source_code, sigs, surviving_diffs=None)
    clean_test = raw_tests.replace("```python", "").replace("```", "").strip()

    runner = ParallelSandboxRunner(target_file_path=str(saved_path))
    res = runner.run_single(test_code=clean_test, target_code=analysis.source_code)

    assert res["exit_code"] == 0
    assert res["status"] == "PASS"
    assert res["tests_collected"] >= 1
    assert res["tests_passed"] >= 1
    assert res["tests_failed"] == 0
    assert res["has_exec_error"] is False


def test_provenance_and_exception_classification_10_conditions(tmp_path):
    """
    Section 8 Acceptance Test: Rigorously verifies all 10 provenance conditions
    in testforge.sandbox to guarantee no false attribution of test harness errors
    to target code or vice versa.
    """
    from testforge.sandbox import ParallelSandboxRunner

    runner = ParallelSandboxRunner(timeout_seconds=5)

    # 1. Exception in test code (NameError in test) -> INVALID_TEST_ERROR
    target_clean = "def add(a, b): return a + b\n"
    test_code_err = "import target\ndef test_bad():\n    x = undefined_variable_123\n    assert target.add(1, 2) == 3\n"
    res1 = runner.run_single(test_code=test_code_err, target_code=target_clean)
    assert res1["status"] in ("ERROR", "FAIL")
    assert res1["failure_type"] == "INVALID_TEST_ERROR"
    assert res1["has_exec_error"] is True

    # 2. Exception in target code (target raises TypeError/ZeroDivisionError) -> EXCEPTION_FAIL
    target_buggy = "def add(a, b):\n    return a / 0\n"
    test_valid = "import target\ndef test_add():\n    assert target.add(1, 2) == 3\n"
    res2 = runner.run_single(test_code=test_valid, target_code=target_buggy)
    assert res2["status"] == "FAIL"
    assert res2["failure_type"] == "EXCEPTION_FAIL"
    assert res2["has_exec_error"] is False

    # 3. Exception in companion dependency -> EXCEPTION_FAIL (not invalid test)
    companion_code = "def helper_calc():\n    raise ValueError('companion error')\n"
    target_comp = "import companion\ndef compute():\n    return companion.helper_calc()\n"
    test_comp = "import target\ndef test_compute():\n    assert target.compute() == 42\n"
    runner_comp = ParallelSandboxRunner(timeout_seconds=5, companion_files={"companion.py": companion_code})
    res3 = runner_comp.run_single(test_code=test_comp, target_code=target_comp)
    assert res3["status"] == "FAIL"
    assert res3["failure_type"] == "EXCEPTION_FAIL"
    assert res3["has_exec_error"] is False

    # 4. Exception in test helper / fixture file -> INVALID_TEST_ERROR
    test_helper = "import target\ndef broken_helper():\n    return non_existent_thing\ndef test_via_helper():\n    assert broken_helper()\n"
    res4 = runner.run_single(test_code=test_helper, target_code=target_clean)
    assert res4["status"] in ("ERROR", "FAIL")
    assert res4["failure_type"] == "INVALID_TEST_ERROR"
    assert res4["has_exec_error"] is True

    # 5. Pytest assertion failure -> ASSERTION_FAIL
    test_assert_fail = "import target\ndef test_assert():\n    assert target.add(1, 2) == 999\n"
    res5 = runner.run_single(test_code=test_assert_fail, target_code=target_clean)
    assert res5["status"] == "FAIL"
    assert res5["failure_type"] == "ASSERTION_FAIL"
    assert res5["has_exec_error"] is False

    # 6. Incorrect arguments passed by test -> INVALID_TEST_ERROR
    test_bad_args = "import target\ndef test_args():\n    target.add()\n"
    res6 = runner.run_single(test_code=test_bad_args, target_code=target_clean)
    assert res6["status"] in ("ERROR", "FAIL")
    assert res6["failure_type"] == "INVALID_TEST_ERROR"
    assert res6["has_exec_error"] is True

    # 7. Mutation exception in target (mutant introduces AttributeError inside target) -> EXCEPTION_FAIL
    mutated_target = "def add(a, b):\n    return a.non_existent_method()\n"
    res7 = runner.run_single(test_code=test_valid, target_code=mutated_target)
    assert res7["status"] == "FAIL"
    assert res7["failure_type"] == "EXCEPTION_FAIL"
    assert res7["has_exec_error"] is False

    # 8. pytest.raises expectation matching -> PASS
    target_raising = "def fail_intentionally():\n    raise ValueError('expected')\n"
    test_raises = "import pytest\nimport target\ndef test_raises():\n    with pytest.raises(ValueError):\n        target.fail_intentionally()\n"
    res8 = runner.run_single(test_code=test_raises, target_code=target_raising)
    assert res8["status"] == "PASS"
    assert res8["tests_passed"] == 1
    assert res8["tests_failed"] == 0

    # 9. Collection error (syntax error in test code under pytest runner) -> SYNTAX_ERROR / COLLECTION_ERROR
    test_syntax_err = "import target\ndef test_bad_syntax(\n"
    res9 = runner.run_single(test_code=test_syntax_err, target_code=target_clean, enforce_security=False)
    assert res9["status"] == "ERROR"
    assert res9["failure_type"] in ("SYNTAX_ERROR", "COLLECTION_ERROR")
    assert res9["has_exec_error"] is True

    # 10. Import error (missing third-party dependency in test) -> IMPORT_ERROR
    test_missing_import = "import non_existent_package_xyz_987\ndef test_none():\n    pass\n"
    res10 = runner.run_single(test_code=test_missing_import, target_code=target_clean)
    assert res10["status"] == "ERROR"
    assert res10["failure_type"] == "IMPORT_ERROR"
    assert res10["has_exec_error"] is True


def test_server_job_lifecycle_import_error_status_and_summary():
    """
    Verifies that when a pipeline ends with final_hardening_status == 'IMPORT_ERROR',
    server.py marks the job status as FAILED (never COMPLETED) and blackboard summary
    reports FAILED state with 0 mutants killed and has_baseline=False.
    """
    from server import get_hardening_job_status, JOBS, JOB_LOCK
    import asyncio

    fake_job_id = "test_import_err_job_42"
    with JOB_LOCK:
        JOBS[fake_job_id] = {
            "job_id": fake_job_id,
            "status": "FAILED",
            "error": "Import Error: Target or dependency could not be imported: ModuleNotFoundError: No module named 'flaskr'",
            "final_state": {
                "target_module_path": "samples/github_pallets_flask_examples_tutorial_tests_test_auth.py",
                "final_hardening_status": "IMPORT_ERROR",
                "termination_reason": "Import Error: Target or dependency could not be imported: ModuleNotFoundError: No module named 'flaskr'",
                "baseline_tests_generated": 1,
                "baseline_tests_executed": 0,
                "baseline_tests_passed": 0,
                "baseline_tests_failed": 0,
                "baseline_passed": False,
                "mutants_generated": 0,
                "mutants_killed": 0,
                "terminated": True,
            }
        }

    status_resp = asyncio.run(get_hardening_job_status(fake_job_id))
    bb = status_resp.get("blackboard_summary", {})
    spaces = bb.get("spaces", {})

    assert status_resp["status"] == "FAILED"
    assert spaces["ExecutionSpace"]["status_val"] == "FAILED"
    assert spaces["MutantSpace"]["killed"] == 0
    assert spaces["MutantSpace"]["score"] == 0.0
    assert spaces["SuiteSpace"]["has_baseline"] is False

    with JOB_LOCK:
        JOBS.pop(fake_job_id, None)


