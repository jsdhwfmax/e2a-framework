"""build_profile_llm matches the three consumers' profile selection.

Frozen branch (identical in all three; simulated rules stay local and are not imported):
- order-to-cash 4ac698329930b0a12929f12789894aad7e2a8603 build_o2c_llm
- payment-reconciliation 3897b3ff759bdf03ce67a17894b83ef194cb1ab9 build_triage_llm
- financial-settlement 5061e655ad3f932698a3f53f621c26e6c9bf4a2d build_audit_llm
"""
import json
import os
import subprocess
import sys

import pytest

from e2a import build_profile_llm
from e2a_simulated_llm import SimulatedLLMService


def legacy_select(profile, simulated_factory, bind_profile, getenv):
    """The shared lines of the three facades, with the managed import injected."""
    profile = (profile if profile is not None else getenv("E2A_PROVIDER_PROFILE", "")).strip()
    if profile and profile != "simulated":
        return bind_profile(profile).llm_service
    return simulated_factory()


class _Bound:
    def __init__(self, service):
        self.llm_service = service


class _Boom(RuntimeError):
    pass


def test_selection_matches_the_legacy_branch_for_every_recorded_shape(monkeypatch):
    monkeypatch.setenv("E2A_PROVIDER_PROFILE", "  from-env  ")
    service = object()
    seen = []

    def bind(name):
        seen.append(name)
        return _Bound(service)

    def factory():
        return "simulated-rules"

    cases = [None, "", "   ", "simulated", "  simulated  ", "Simulated", "  named  "]
    recorded = []
    for profile in cases:
        seen.clear()
        new = build_profile_llm(profile, factory, bind_profile=bind)
        new_seen = list(seen)
        seen.clear()
        old = legacy_select(profile, factory, bind, os.getenv)
        assert new == old and seen == new_seen
        recorded.append(new_seen)
    assert recorded == [["from-env"], [], [], [], [], ["Simulated"], ["named"]]


def test_unset_env_explicit_override_and_whitespace(monkeypatch):
    monkeypatch.delenv("E2A_PROVIDER_PROFILE", raising=False)
    made = []

    def factory():
        made.append(object())
        return made[-1]

    def bind(name):
        raise AssertionError(name)

    assert build_profile_llm(None, factory, bind_profile=bind) is made[0]
    assert build_profile_llm("simulated", factory, bind_profile=bind) is made[1]
    assert made[0] is not made[1]

    monkeypatch.setenv("E2A_PROVIDER_PROFILE", "from-env")
    assert build_profile_llm("simulated", factory, bind_profile=bind) is made[2]
    assert build_profile_llm("", factory, bind_profile=bind) is made[3]
    assert build_profile_llm("   ", factory, bind_profile=bind) is made[4]
    seen = []

    def remember(name):
        seen.append(name)
        return _Bound(("bound", name))

    assert build_profile_llm(None, factory, bind_profile=remember) == ("bound", "from-env")
    assert build_profile_llm("  named  ", factory, bind_profile=remember) == ("bound", "named")
    assert seen == ["from-env", "named"]
    assert len(made) == 5


def test_managed_path_returns_the_resolver_object_and_skips_the_factory():
    calls = []
    service = object()

    def factory():
        calls.append("factory")
        return "nope"

    def bind(name):
        calls.append(name)
        return _Bound(service)

    assert build_profile_llm("  named  ", factory, bind_profile=bind) is service
    assert calls == ["named"]


def test_injected_binder_exception_propagates_and_a_missing_import_stays_lazy():
    def factory():
        raise AssertionError("factory")

    def explode(name):
        raise _Boom(f"refuse {name}")

    with pytest.raises(_Boom, match="refuse named"):
        build_profile_llm(" named ", factory, bind_profile=explode)

    def missing(name):
        import e2a_managed_not_installed
        return e2a_managed_not_installed.bindings_from_profile(name)

    with pytest.raises(ImportError, match="e2a_managed_not_installed"):
        build_profile_llm("named", factory, bind_profile=missing)
    assert build_profile_llm("simulated", lambda: "local", bind_profile=missing) == "local"


def test_default_resolver_uses_core_profiles_and_unknown_names_keep_their_error(tmp_path):
    path = tmp_path / "neutral.json"
    path.write_text(json.dumps({
        "name": "neutral", "provider": "neutral",
        "bindings": {"llm_service": "e2a_simulated_llm:SimulatedLLMService"},
    }))
    calls = []

    def factory():
        calls.append(1)
        return object()

    first = build_profile_llm(str(path), factory)
    second = build_profile_llm(str(path), factory)
    assert calls == []
    assert isinstance(first, SimulatedLLMService) and isinstance(second, SimulatedLLMService)
    assert first is not second
    with pytest.raises(FileNotFoundError, match="no profile named 'missing-profile'"):
        build_profile_llm("missing-profile", factory)


def test_hypothetical_facades_keep_local_rules_and_callback_semantics():
    """Later adoption shape: local simulated rules, trusted lazy resolver. Consumers are not edited."""
    def facade(profile, rules, bind_profile):
        return build_profile_llm(profile, lambda: {"rules": list(rules)}, bind_profile=bind_profile)

    def managed(name):
        return _Bound(("managed", name))

    o2c = ("router", "intake", "execution", "finance", "knowledge")
    triage = ("triage:propose",)
    audit = ("audit:explain",)
    assert facade(None, o2c, managed) == {"rules": list(o2c)}
    assert facade("simulated", triage, managed) == {"rules": list(triage)}
    assert facade("  named  ", audit, managed) == ("managed", "named")
    assert facade("", o2c, managed)["rules"][0] == "router"


def test_installed_package_imports_without_a_managed_provider():
    script = r"""
import sys
from e2a import PagedIndex, build_profile_llm
assert "e2a_managed" not in sys.modules
marker = object()
assert build_profile_llm(None, lambda: marker) is marker
assert build_profile_llm("simulated", lambda: marker) is marker
assert "e2a_managed" not in sys.modules
print("ok", PagedIndex.__name__)
"""
    proc = subprocess.run(
        [sys.executable, "-I", "-c", script],
        check=False, capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "ok PagedIndex" in proc.stdout
