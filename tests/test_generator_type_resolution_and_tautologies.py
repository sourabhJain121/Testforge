import pytest
from testforge.intelligent_generator import (
    IntelligentASTSynthesizer,
    CallableInfo,
    ClassInfo,
    ReferenceExecutor,
)


def test_generator_strips_typing_prefixes_and_generates_dict_for_mapping():
    """Verify that parameters annotated with t.Mapping or typing.Dict receive dict inputs, not integers."""
    sample_code = '''
import typing as t

class SampleConfig:
    def from_mapping(self, mapping: t.Mapping[str, t.Any] | None = None) -> bool:
        if mapping:
            return True
        return False
'''
    synth = IntelligentASTSynthesizer()
    discovery = synth.discover_callables(sample_code)
    cls_info = next(c for c in discovery.classes if c.name == "SampleConfig")
    method_sig = next(m for m in cls_info.methods if m.name == "from_mapping")

    pos_args, kw_args = synth._build_nominal_args_dict(method_sig)
    assert len(pos_args) == 1
    assert isinstance(pos_args[0], dict)
    assert "KEY_1" in pos_args[0]


def test_generator_prioritizes_explicit_str_over_ast_sequence_inference():
    """Verify that explicit string annotation is not overridden by AST sequence inference when len() is used."""
    sample_code = '''
class SampleRegistry:
    def get_namespace(self, namespace: str, lowercase: bool = True) -> dict:
        prefix_len = len(namespace)
        return {"len": prefix_len}
'''
    synth = IntelligentASTSynthesizer()
    discovery = synth.discover_callables(sample_code)
    cls_info = next(c for c in discovery.classes if c.name == "SampleRegistry")
    method_sig = next(m for m in cls_info.methods if m.name == "get_namespace")

    pos_args, kw_args = synth._build_nominal_args_dict(method_sig)
    assert len(pos_args) >= 1
    assert isinstance(pos_args[0], str)
    assert pos_args[0] == "test"


def test_generator_class_initialization_contains_meaningful_assertions():
    """Verify that classes with __init__ but without public methods have non-empty initialization tests."""
    sample_code = '''
class DescriptorAttr:
    def __init__(self, name: str, converter=None):
        self.__name__ = name
        self.converter = converter
'''
    synth = IntelligentASTSynthesizer()
    res = synth.synthesize_test_suite(sample_code)
    assert res.total_test_count >= 1
    assert "assert obj.__name__ == 'test'" in res.test_code
    assert "assert obj.converter == 1" in res.test_code


def test_generator_removes_tautological_exported_assertions():
    """Verify fallback module export assertion does not contain len(exported) >= 0."""
    sample_code = '''
# Module with constants and definitions but no standalone callables
CONST_A = 42
CONST_B = "hello"
'''
    synth = IntelligentASTSynthesizer()
    res = synth.synthesize_test_suite(sample_code)
    assert "assert len(exported) >= 0" not in res.test_code
    assert "hasattr(target, 'CONST_A')" in res.test_code or "CONST_A" in res.test_code
