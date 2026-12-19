"""Profile-or-simulated model bootstrap.

Applications keep their own simulated rules. This module only chooses the
profile and returns either a fresh simulated service or the bound
``llm_service``. It calls ``bindings_from_profile`` and does not import a
managed-provider package.
"""
from typing import Any, Callable

from .bindings import Bindings, bindings_from_profile
from .config import resolve_config


def build_profile_llm(
    profile: str | None,
    simulated_factory: Callable[[], Any],
    *,
    bind_profile: Callable[[str], Bindings] | None = None,
) -> Any:
    """Resolve a profile and return a fresh simulated or bound LLM service.

    ``None`` reads the registered ``provider_profile`` key
    (``E2A_PROVIDER_PROFILE``; empty when unset). Any other argument,
    including ``""`` or whitespace, replaces that value and is then stripped.
    An empty selection or the exact, case-sensitive marker ``simulated``
    calls ``simulated_factory`` once and does not call a resolver. Any other
    name is passed, stripped, to ``bind_profile`` or, by default,
    ``bindings_from_profile``. The returned object is that result's
    ``llm_service``. Each call builds a new service: nothing here is cached.
    The resolver's exception propagates unchanged.

    Core does not import managed providers, even lazily. A deployment that
    still has to call a legacy binding entry point passes that import inside
    ``bind_profile``.

    Example::

        from e2a import build_profile_llm

        service = build_profile_llm(None, make_simulated)
        named = build_profile_llm("my-profile", make_simulated)
    """
    selected = profile if profile is not None else resolve_config("provider_profile")
    selected = ("" if selected is None else selected).strip()
    if not selected or selected == "simulated":
        return simulated_factory()

    resolver = bindings_from_profile if bind_profile is None else bind_profile
    return resolver(selected).llm_service
