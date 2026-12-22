"""v1.19.0: the configuration schema (e2a.config_schema) agrees with the code.

The committed export is current; every preset is accepted by the code; every error rule's
example is refused by the schema's check (naming that rule) and by the code that the rule
names; the keys, seams, profile fields and unscopable keys are E2A's own."""
import json
from pathlib import Path

import pytest

from e2a import bindings as B
from e2a import config_schema as S
from e2a.config import E2A_CONFIG, UNSCOPABLE_KEYS, scoped_config, unknown_config_keys

ROOT = Path(__file__).resolve().parents[1]
DOC = S.document()
PRESETS = {p['id']: p for p in DOC['presets']}
ERROR_RULES = [r for r in DOC['rules'] if r['kind'] == 'error']


def code_refuses(kind, data):
    """What E2A itself does with the data: the exception or the typo list, or None."""
    if kind == 'config':
        try:
            unknown = unknown_config_keys({k: v for k, v in data.items() if k != 'scopes'})
            if unknown:
                return f'unknown keys {unknown}'
            scoped_config(data, agent_name='triage', tenant_id='acme')
            for label in data.get('scopes') or {}:            # every overlay, not only the two above
                who, _, name = label.partition(':')
                scoped_config(data, **({'tenant_id': name} if who == 'tenant' else {'agent_name': name}))
        except ValueError as error:
            return str(error)
        return None
    try:
        profile = B.Profile.from_dict(data)
        bindings = B.Bindings(profile)
        for seam in bindings.bound():
            bindings.get(seam)
    except (KeyError, ValueError, FileNotFoundError, PermissionError, ImportError) as error:
        return repr(error)
    return None


def test_the_committed_export_is_current():
    committed = json.loads((ROOT / 'schema' / 'e2a-config.schema.json').read_text(encoding='utf-8'))
    assert committed == json.loads(json.dumps(DOC)), 'run: python -m e2a.config_schema export schema/e2a-config.schema.json'


def test_the_document_is_read_from_the_code():
    import e2a_simulated_llm
    from e2a.config import _CORE_KEYS
    exported = [k['key'] for k in DOC['keys']]
    assert set(exported) == set(_CORE_KEYS) | {c.key for c in e2a_simulated_llm.CONFIG_KEYS}
    assert all(E2A_CONFIG[k['key']].default == k['default'] or k.get('default_text') for k in DOC['keys'])
    assert DOC['profile']['seams'] == list(B.SEAMS)
    assert set(DOC['profile']['fields']) == B._PROFILE_FIELDS
    assert set(DOC['scopes']['unscopable']) == UNSCOPABLE_KEYS
    assert DOC['profile']['shipped'] == B.available_profiles()
    assert all(k['type'] in ('string', 'integer', 'number', 'boolean', 'array', 'object') for k in DOC['keys'])
    by_key = {k['key']: k for k in DOC['keys']}
    assert by_key['max_token_budget']['default'] is None and by_key['max_token_budget']['default_text'] == 'no limit'
    assert by_key['auth_token'].get('secret') and by_key['llm_service'].get('object')
    assert not by_key['temperature'].get('object')


@pytest.mark.parametrize('pid', list(PRESETS))
def test_every_preset_is_accepted_by_the_schema_and_the_code(pid):
    preset = PRESETS[pid]
    assert [p for p in S.check(preset['applies_to'], preset['data']) if p['kind'] != 'warning'] == []
    assert code_refuses(preset['applies_to'], preset['data']) is None


@pytest.mark.parametrize('rule', ERROR_RULES, ids=[r['id'] for r in ERROR_RULES])
def test_every_error_rule_is_refused_by_the_schema_and_the_code(rule):
    assert rule.get('enforced_by') and rule.get('example')
    preset = PRESETS[rule['example']['preset']]
    bad = S.apply_example(preset['data'], rule['example'])
    assert rule['id'] in [p['rule'] for p in S.check(preset['applies_to'], bad)]
    assert code_refuses(preset['applies_to'], bad) is not None


def test_warnings_match_what_the_code_does():
    literal = dict(PRESETS['profile-team-local']['data'], config={'auth_token': 'abc'})
    assert 'profile.literal_secret' in [p['rule'] for p in S.check('profile', literal)]
    assert B.Profile.from_dict(literal).literal_secrets == ['auth_token']
    typo = dict(PRESETS['profile-team-local']['data'], config={'temprature': 0.1})
    assert [p['kind'] for p in S.check('profile', typo)] == ['warning']        # E2A keeps it and never reads it
    assert code_refuses('profile', typo) is None


def test_an_extending_profile_inherits_its_provider():
    child = {'name': 'child', 'extends': 'simulated'}
    assert S.check('profile', child) == [] and code_refuses('profile', child) is None
    assert B.Profile.from_dict(child).provider == 'simulated'


def test_the_export_does_not_depend_on_what_else_was_registered():
    from e2a.config import ConfigKey, register_config_key
    register_config_key(ConfigKey('a_project_key_for_this_test', None, 1, int, 'Project', 'this test'))
    assert S.document() == DOC
    assert S.check('config', {'a_project_key_for_this_test': 2}) == []   # registered: not a typo


def test_builder_checks():
    problems = S.check('config', {'temperature': 'hot', 'llm_service': 'x', 'io_custom': 1})
    assert {(p['path'], p['rule']) for p in problems} == {('temperature', 'config.type'), ('llm_service', 'config.object')}
    assert S.check('profile', dict(PRESETS['profile-team-local']['data'],
                                   config={'max_output_tokens': '${MAX_TOKENS:-512}'})) == []


def test_the_cli_checks_a_file(tmp_path, capsys):
    good, bad = tmp_path / 'good.json', tmp_path / 'bad.json'
    good.write_text(json.dumps(PRESETS['config-scoped']['data']))
    bad.write_text(json.dumps({'scopes': {'acme': {}}}))
    assert S._main(['check', 'config', str(good)]) == 0
    assert S._main(['check', 'config', str(bad)]) == 1 and 'scopes.label' in capsys.readouterr().out
