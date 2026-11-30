import pytest
from testforge.sandbox import _populate_target_aliases, _evaluate_single_mutant_in_memory, ParallelSandboxRunner
from testforge.ingestion import resolve_relative_package_imports


def test_resolve_relative_package_imports_for_example_apps():
    """Verify that example applications have their subpackage structure preserved."""
    code = "from . import app\nfrom .views import add\n"
    res = resolve_relative_package_imports(
        code,
        file_path="examples/javascript/js_example/views.py",
        repo="flask"
    )
    assert "from js_example import app" in res
    assert "from js_example.views import add" in res


def test_in_memory_sandbox_resolves_local_package_and_companion_submodules():
    """Verify that _evaluate_single_mutant_in_memory mounts packages without ModuleNotFoundError."""
    target_code = '''from flask import Flask
app = Flask(__name__)
from js_example import views
'''
    companion_files = {
        "views.py": "def add(a, b): return a + b",
        "js_example/views.py": "def add(a, b): return a + b"
    }
    test_code = '''import pytest
from target import *

def test_app_created():
    import target
    assert target.app is not None
    assert hasattr(target, "views")
'''
    res = _evaluate_single_mutant_in_memory(
        test_code=test_code,
        mutated_code=target_code,
        target_file_path="/app/samples/github_pallets_flask_examples_javascript_js_example___init__.py",
        companion_files=companion_files
    )
    assert res is not None
    assert res["status"] == "PASS"
    assert res["tests_passed"] == 1
    assert res["tests_failed"] == 0
    assert "ModuleNotFoundError" not in res.get("stderr", "")


def test_parallel_sandbox_runner_executes_package_with_companions():
    """Verify end-to-end ParallelSandboxRunner execution of package __init__.py with companion files."""
    target_code = '''from flask import Flask
app = Flask(__name__)
from js_example import views
'''
    companion_files = {
        "views.py": "def add(a, b): return a + b",
        "js_example/views.py": "def add(a, b): return a + b"
    }
    test_code = '''import pytest
from target import *

def test_app_created():
    import target
    assert target.app is not None
'''
    runner = ParallelSandboxRunner(companion_files=companion_files)
    base_res = runner.run_single(
        test_code=test_code,
        target_code=target_code,
        target_file_path="/app/samples/github_pallets_flask_examples_javascript_js_example___init__.py"
    )
    assert base_res["status"] == "PASS"
    assert base_res["tests_passed"] == 1
    assert base_res["tests_failed"] == 0
