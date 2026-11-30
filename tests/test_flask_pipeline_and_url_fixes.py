"""
test_flask_pipeline_and_url_fixes.py - Regression & Sanity Verification for Flask Package Ingestion,
AST Constant Discovery, Prompt Extraction, and False Baseline Verdict Elimination.
"""

import pytest
from testforge.github_service import FetchedFileContent, GitHubRepoService
from testforge.intelligent_generator import IntelligentASTSynthesizer
from testforge.mutator import ASTMutator
from testforge.orchestrator import TestForgeOrchestrator
from testforge.llm_client import HybridLLMClient


def test_intelligent_generator_constants_attribute_safety():
    """Verify IntelligentASTSynthesizer does not crash with AttributeError on discovery.constants."""
    # Source with no functions or classes, only import statements and tests
    code = """
import pytest
from flask import Flask

def test_dummy():
    assert True
"""
    synth = IntelligentASTSynthesizer()
    res = synth.synthesize_test_suite(code)
    assert res is not None
    assert "def test_" in res.test_code
    assert "test_module_import_and_exports" in res.test_code or "test_module_structure" in res.test_code or "test_dummy" in res.test_code


def test_prompt_code_block_extraction_safety():
    """Verify HybridLLMClient correctly extracts source code when system instruction contains markdown code examples."""
    prompt = """
You are a Principal Software QA Engineer.
Rules:
1. Output ONLY executable Python code within a single ```python ... ``` markdown block.
2. Target boundary values.

### Target Source Code to Test:
```python
from flask import Flask
app = Flask(__name__)
```
"""
    client = HybridLLMClient()
    # Route to AST synthesizer
    raw_res = client._route_to_ast_synthesizer(prompt)
    assert raw_res is not None
    assert "def test_" in raw_res
    # Should not have failed or evaluated empty ellipsis
    assert "test_module_lookup_object_app" in raw_res or "test_module_import_and_exports" in raw_res


def test_assign_mutation_and_companion_execution():
    """Verify ASTMutator mutates variable assignments and that parallel sandbox evaluates mutants with companion files."""
    init_code = """
from flask import Flask

app = Flask(__name__)

from js_example import views
"""
    views_code = """
from js_example import app

@app.route("/")
def index():
    return "Hello"
"""
    muts = ASTMutator.mutate(init_code)
    assert len(muts) >= 1
    # Check that assignment was mutated
    assert any("app = None" in m.mutated_code_snippet or "app = None" in m.unified_diff for m in muts)

    orch = TestForgeOrchestrator(
        target_source_code=init_code,
        target_file_path="samples/github_pallets_flask_examples_javascript_js_example___init__.py",
        max_iterations=1,
        target_mutation_score=85.0,
        companion_files={
            "views.py": views_code,
            "js_example/views.py": views_code,
            "js_example/__init__.py": init_code
        }
    )
    state = orch.run()
    assert state.baseline_passed is True
    assert state.baseline_tests_passed > 0
    assert state.baseline_line_coverage == 100.0
    assert state.final_hardening_status == "SUCCESS"
    assert state.final_mutation_score == 100.0


def test_repository_ingestion_attaches_relative_package_companions(tmp_path, monkeypatch):
    """A direct GitHub file import must retain companions needed by package imports."""
    source_by_path = {
        "pkg/blog.py": "from .auth import login_required\nfrom .db import get_db\n",
        "pkg/auth.py": "def login_required(view):\n    return view\n",
        "pkg/db.py": "def get_db():\n    return object()\n",
        "pkg/__init__.py": "PACKAGE_NAME = 'fixture'\n",
    }

    def fake_fetch(self, owner, repo, commit_sha, file_path):
        content = source_by_path[file_path]
        return FetchedFileContent(
            path=file_path,
            content=content,
            sha256="test-sha",
            line_count=len(content.splitlines()),
            size_bytes=len(content),
            commit_sha=commit_sha,
            raw_url=f"https://raw.githubusercontent.com/{owner}/{repo}/{commit_sha}/{file_path}",
            github_url=f"https://github.com/{owner}/{repo}/blob/{commit_sha}/{file_path}",
        )

    monkeypatch.setattr(GitHubRepoService, "fetch_file_content", fake_fetch)
    _, analysis = GitHubRepoService().ingest_repository_file(
        "owner", "repo", "commit", "pkg/blog.py", output_dir=str(tmp_path)
    )

    assert set(analysis.companion_files) == {"auth.py", "db.py", "pkg/auth.py", "pkg/db.py", "pkg/__init__.py"}
    assert analysis.companion_files["pkg/__init__.py"] == "PACKAGE_NAME = 'fixture'\n"


def test_repository_ingestion_attaches_src_layout_absolute_package(tmp_path, monkeypatch):
    """Absolute imports must find a repository package exposed from ``src/``."""
    source_by_path = {
        "example/make_celery.py": "from task_app import create_app\ncreate_app()\n",
        "example/src/task_app/__init__.py": "from . import views\ndef create_app():\n    return views.app\n",
        "example/src/task_app/views.py": "from . import tasks\napp = tasks.app\n",
        "example/src/task_app/tasks.py": "app = object()\n",
    }

    def fake_fetch(self, owner, repo, commit_sha, file_path):
        content = source_by_path[file_path]
        return FetchedFileContent(
            path=file_path,
            content=content,
            sha256="test-sha",
            line_count=len(content.splitlines()),
            size_bytes=len(content),
            commit_sha=commit_sha,
            raw_url=f"https://raw.githubusercontent.com/{owner}/{repo}/{commit_sha}/{file_path}",
            github_url=f"https://github.com/{owner}/{repo}/blob/{commit_sha}/{file_path}",
        )

    monkeypatch.setattr(GitHubRepoService, "fetch_file_content", fake_fetch)
    _, analysis = GitHubRepoService().ingest_repository_file(
        "owner", "repo", "commit", "example/make_celery.py", output_dir=str(tmp_path)
    )

    assert analysis.companion_files["task_app/__init__.py"].startswith("from . import views")
    assert analysis.companion_files["task_app/views.py"].startswith("from . import tasks")
    assert analysis.companion_files["task_app/tasks.py"] == "app = object()\n"
