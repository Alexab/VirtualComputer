"""Контракт между основной проверкой и вызовами функций в том же процессе."""

import pytest

from vcomputer.function_checks import mismatches, observe, requests


def _check(spec, **functions):
    observed = {}
    for batch in requests(spec):
        assert all("expected" not in call and "output" not in call for call in batch["calls"])
        observed[batch["name"]] = observe(functions.get(batch["name"]), batch["calls"])
    return list(mismatches(spec, {"function_results": observed}))


def test_functions_share_a_namespace_but_results_are_independent_snapshots():
    values = []

    def append(n):
        values.append(n)
        return values

    spec = {"name": "append", "calls": [{"args": [7], "expected": [7]}, {"args": [9], "expected": [7, 9]}],
            "functions": [{"name": "read", "calls": [{"expected": [7, 9]}]}]}
    assert not _check(spec, append=append, read=lambda: values)
    values.clear()
    errors = _check(spec, append=append)
    assert len(errors) == 1 and errors[0][1] == "read"


@pytest.mark.parametrize("given,wanted", [(True, 1), (False, 0), (1, True), (0.0, False),
                                            ({"bits": [1, False]}, {"bits": [1, 0]})])
def test_boolean_is_not_a_substitute_for_a_number(given, wanted):
    assert _check({"name": "f", "calls": [{"expected": wanted}]}, f=lambda: given)


def test_numbers_and_byte_buffers_may_have_an_explicit_type():
    calls = [{"expected": 1, "result_type": "number"}]
    spec = {"name": "f", "calls": calls}
    assert not _check(spec, f=lambda: 1.0)
    assert _check(spec, f=lambda: True)
    calls[0]["result_type"] = "int"
    assert _check(spec, f=lambda: 1.0)
    spec = {"name": "f", "result_type": "bytes", "calls": [{"expected": [128]}]}
    assert not _check(spec, f=lambda: bytes([128]))
    assert _check(spec, f=lambda: [128])


def test_input_copy_includes_keywords_and_nested_boolean_values():
    def change(*, data):
        data[0][0] = 1
        return 42

    call = {"kwargs": {"data": [[True]]}, "expected": 42, "preserve_inputs": True}
    errors = _check({"name": "f", "calls": [call]}, f=change)
    assert len(errors) == 1 and errors[0][0] == "Входные данные"


def test_output_only_and_quiet_calls_are_separate_from_return_value():
    spec = {"name": "show", "calls": [{"args": ["а"], "output": "а\n"}]}
    assert not _check(spec, show=lambda s: print(s, end="\r\n"))
    assert _check(spec, show=lambda s: s)
    spec = {"name": "show", "quiet": True, "calls": [{"args": [7], "expected": 7}]}
    assert _check(spec, show=lambda n: print(n) or n)
    assert not _check(spec, show=lambda n: n)


def test_exception_is_reported_at_the_call_it_belongs_to():
    spec = {"name": "f", "calls": [{"args": [0], "expected": 0}, {"args": [1], "expected": 1}]}
    errors = _check(spec, f=lambda n: 1 / n)
    assert len(errors) == 1 and "вызов 1" in errors[0][1] and "ZeroDivisionError" in errors[0][3]
