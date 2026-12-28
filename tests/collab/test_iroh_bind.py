"""Binding iroh to the event loop, under either name the call has had.

iroh 2.0 renamed `uniffi_set_event_loop` to `uniffi_set_default_event_loop`,
and an install that took it could not share a project. These run without
iroh installed: the bindings are stood in for by objects with one name or
the other.
"""

import types

import pytest

from server.collab.iroh_transport import bind_loop


def test_the_name_before_iroh_two():
    bound = []
    bind_loop(types.SimpleNamespace(uniffi_set_event_loop=bound.append), "loop")
    assert bound == ["loop"]


def test_the_name_from_iroh_two():
    bound = []
    bind_loop(types.SimpleNamespace(uniffi_set_default_event_loop=bound.append), "loop")
    assert bound == ["loop"]


def test_bindings_with_neither_say_so():
    with pytest.raises(RuntimeError, match="bind it to the event loop"):
        bind_loop(types.SimpleNamespace(), "loop")
