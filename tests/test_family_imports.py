"""v1.20.0: what a first-time user meets when the family's packages are combined."""
import importlib.util
import subprocess
import sys

import pytest

import e2a
import e2a_cqrs_base


@pytest.mark.parametrize('name', ['NFRViolationError', 'DehydrationInterrupt'])
def test_both_profiles_raise_the_same_error_classes(name):
    assert getattr(e2a_cqrs_base, name) is getattr(e2a, name)


@pytest.mark.skipif(importlib.util.find_spec('a2c_base') is not None, reason='a2c-framework is installed')
def test_ai_dlc_without_a2c_says_what_to_install():
    done = subprocess.run([sys.executable, '-I', '-c', 'import ai_dlc_pipeline'], capture_output=True, text=True)
    assert done.returncode and 'a2c-framework, which is not installed' in done.stderr
