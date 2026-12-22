"""E2A: the configuration registry and the profile format, machine-readable (v1.19.0).

    python -m e2a.config_schema export [FILE]          write the document (default: stdout)
    python -m e2a.config_schema check profile FILE     check a profile file
    python -m e2a.config_schema check config FILE      check a config dict (with scopes)

E2A takes its settings from E2A_CONFIG (resolve_config: keyword > config > environment
variable > profile > default) and its provider bindings from a profile. This module
describes both as one JSON document, so a form, a linter or a coding agent can write a
valid profile or config without reading the code:

  keys            every registered key: type, default, environment variable, group,
                  who reads it, per-class defaults, secret, and "object" for the keys
                  that hold an object (a bound seam or one set in code), not a value
  profile         the profile fields, the seams a binding may name, the shipped profiles
  scopes          the overlay labels and the keys a scope may not set
  rules           what E2A refuses (kind "error", each naming the code that enforces it
                  and carrying an example), plus "warning" and "builder" checks
  presets         ready profiles and config dicts

Everything is read from the code: E2A_CONFIG, SEAMS, _PROFILE_FIELDS, UNSCOPABLE_KEYS and
the shipped profiles. tests/test_config_schema.py checks that the committed export is
current, that every preset is accepted by the code and that every error rule's example is
refused by it.
"""
import copy
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

from e2a import bindings as _bindings
from e2a.config import _CORE_KEYS, E2A_CONFIG, UNSCOPABLE_KEYS, _to_bool, _to_json_list, _to_json_map

SCHEMA_VERSION = '1.0'
RESOLUTION_ORDER = ['keyword argument', 'config dict (scopes overlay here)', 'environment variable',
                    'profile config', 'per-class default', 'default']
PLACEHOLDER = r'^\$\{[A-Z0-9_]+(:-.*)?\}$'
BINDING = r'^[A-Za-z_][A-Za-z0-9_.]*:[A-Za-z_][A-Za-z0-9_]*$'
SCOPE_LABEL = r'^(tenant|agent):.+$'
_TYPES = {str: 'string', int: 'integer', float: 'number', _to_bool: 'boolean', _to_json_list: 'array',
          _to_json_map: 'object', dict: 'object'}
_OBJECT_GROUP = 'Engines (object references)'


def _default(value: Any) -> Dict[str, Any]:
    if isinstance(value, float) and not math.isfinite(value):
        return {'default': None, 'default_text': 'no limit' if value > 0 else str(value)}
    return {'default': value}


def _is_object(spec) -> bool:
    """Holds an object, not a value: a seam, or a key E2A documents as an object reference."""
    return (spec.key in _bindings.SEAMS or spec.group == _OBJECT_GROUP
            or 'object reference' in spec.used_by.lower()) and spec.env is None \
        and spec.cast is str and spec.default is None


def _registered() -> Dict[str, str]:
    """The keys this distribution registers, and by which module: E2A's own, then the bundled simulated
    model's. Keys a project or the separate e2a-adapters package registers at start-up are not included."""
    import e2a_simulated_llm
    out = {k: 'e2a' for k in E2A_CONFIG if k in _CORE_KEYS}
    out.update({spec.key: 'e2a_simulated_llm' for spec in e2a_simulated_llm.CONFIG_KEYS})
    return out


def keys() -> List[Dict[str, Any]]:
    out = []
    for key, module in _registered().items():
        spec = E2A_CONFIG[key]
        entry = {'key': spec.key, 'type': _TYPES[spec.cast], 'group': spec.group, 'env': spec.env,
                 **_default(spec.default), 'used_by': spec.used_by, 'registered_by': module}
        if spec.scoped_defaults:
            entry['scoped_defaults'] = dict(spec.scoped_defaults)
        if spec.secret:
            entry['secret'] = True
        if _is_object(spec):
            entry['object'] = True
        if spec.key in UNSCOPABLE_KEYS:
            entry['unscopable'] = True
        out.append(entry)
    return out


def shipped_profiles() -> List[Dict[str, Any]]:
    folder = Path(_bindings.__file__).parent / 'profiles'
    return [json.loads(p.read_text(encoding='utf-8')) for p in sorted(folder.glob('*.json'))]


def _rule(rid, kind, applies_to, message, enforced_by=None, example=None):
    r = {'id': rid, 'kind': kind, 'applies_to': applies_to, 'message': message}
    if enforced_by:
        r['enforced_by'] = enforced_by
    if example is not None:
        r['example'] = example
    return r


def _ex(preset, **change):
    return {'preset': preset, **change}


RULES = [
    _rule('profile.required', 'error', 'profile',
          'a profile has a name, and a provider unless it extends a profile (it then inherits it)',
          'Profile.from_dict', _ex('profile-team-local', unset=['provider', 'extends'])),
    _rule('profile.unknown_field', 'error', 'profile', 'a profile has only the fields listed in profile.fields',
          'Profile.from_dict', _ex('profile-team-local', set={'models': ['m1']})),
    _rule('profile.unknown_seam', 'error', 'profile', 'a binding names one of the seams in profile.seams',
          'Profile.from_dict', _ex('profile-team-local', set={'bindings': {'llm': 'e2a_simulated_llm:SimulatedLLMService'}})),
    _rule('profile.extends', 'error', 'profile', 'extends names a profile that exists',
          'Profile.load', _ex('profile-team-local', set={'extends': 'no-such-profile'})),
    _rule('profile.binding_format', 'error', 'profile', 'a binding is "package.module:ClassName"',
          'e2a.bindings._import (when the seam is first used)',
          _ex('profile-team-local', set={'bindings': {'llm_service': 'e2a_simulated_llm.SimulatedLLMService'}})),
    _rule('config.unknown_key', 'error', 'config',
          'a config key is registered in E2A_CONFIG (or starts with io_config_prefix, default "io_")',
          'unknown_config_keys (the start-up typo guard)', _ex('config-scoped', set={'temprature': 0.2})),
    _rule('scopes.label', 'error', 'config', 'a scope is "tenant:<id>" or "agent:<name>"',
          'scoped_config', _ex('config-scoped', set={'scopes.acme': {'temperature': 0.0}})),
    _rule('scopes.unscopable', 'error', 'config', 'a scope may not set a key that identifies or guards the request',
          'scoped_config', _ex('config-scoped', set={'scopes.tenant:acme.tenant_id': 'other'})),
    _rule('scopes.unknown_key', 'error', 'config', 'a scope sets registered keys only',
          'scoped_config', _ex('config-scoped', set={'scopes.agent:triage.temprature': 0.0})),
    _rule('profile.unknown_config_key', 'warning', 'profile',
          'a profile config key that is not registered is ignored by E2A (a typo does nothing)',
          'Profile.from_dict keeps it; resolve_config never reads it'),
    _rule('profile.literal_secret', 'warning', 'profile',
          'a secret in a profile should be a ${VAR} placeholder, not a literal value',
          'Profile.from_dict (literal_secrets); Bindings.verify() warns'),
    _rule('config.type', 'builder', ['profile', 'config'],
          'a value has the key\'s type; E2A casts environment and ${VAR} strings, and uses a value given '
          'directly as it is, so this check is the builder\'s own'),
    _rule('config.object', 'builder', ['profile', 'config'],
          'an object key (a seam or an object reference) is bound in profile.bindings or set in code, '
          'not given a value in a file'),
]

PRESETS = [
    {'id': 'profile-simulated', 'applies_to': 'profile', 'title': 'The shipped "simulated" profile',
     'summary': 'E2A\'s deterministic model service: tests, local runs, the default for generated projects.',
     'data': 'shipped:simulated'},
    {'id': 'profile-team-local', 'applies_to': 'profile', 'title': 'A team profile extending "simulated"',
     'summary': 'Keeps the simulated model, and sets admission, structured output and a secret by placeholder.',
     'data': {'name': 'team-local', 'provider': 'simulated', 'extends': 'simulated',
              'description': 'Local runs with stricter structured output and a smaller admission share.',
              'features': [], 'recommends': [],
              'config': {'structured_output_strict': True, 'admission_throttle_floor': 0.2,
                         'reasoning_effort': 'low', 'auth_token': '${TOOLS_AUTH_TOKEN}'}}},
    {'id': 'config-scoped', 'applies_to': 'config', 'title': 'A config dict with tenant and agent scopes',
     'summary': 'One tenant gets a smaller answer budget; one agent a lower temperature. A scope is applied per '
                'call, tenant first, then agent.',
     'data': {'provider_profile': 'simulated', 'max_output_tokens': 2048,
              'scopes': {'tenant:acme': {'max_output_tokens': 1024}, 'agent:triage': {'temperature': 0.0}}}},
]


def document() -> Dict[str, Any]:
    shipped = shipped_profiles()
    presets = copy.deepcopy(PRESETS)
    for p in presets:
        if isinstance(p['data'], str) and p['data'].startswith('shipped:'):
            p['data'] = next(s for s in shipped if s['name'] == p['data'].split(':', 1)[1])
    groups = list(dict.fromkeys(E2A_CONFIG[k].group for k in _registered()))
    return {
        '$schema': 'https://json-schema.org/draft/2020-12/schema', 'title': 'E2A configuration schema',
        'schema_version': SCHEMA_VERSION, 'since': 'e2a-framework v1.19.0',
        'description': __doc__.split('\n\n')[0],
        'resolution_order': RESOLUTION_ORDER, 'groups': groups, 'keys': keys(),
        'keys_note': 'The keys E2A and its bundled simulated model register. A project adds its own with '
                     'register_config_key() at start-up, and e2a-adapters registers the cloud adapters\' keys; '
                     'neither is listed here.',
        'profile': {
            'fields': sorted(_bindings._PROFILE_FIELDS), 'required': ['name', 'provider'],
            'required_note': 'provider may be left out when extends names a profile: it is inherited',
            'seams': list(_bindings.SEAMS), 'binding_pattern': BINDING, 'placeholder_pattern': PLACEHOLDER,
            'shipped': [s['name'] for s in shipped],
            'json_schema': {
                'type': 'object', 'additionalProperties': False, 'required': ['name'],
                'properties': {
                    'name': {'type': 'string', 'title': 'Profile name'},
                    'provider': {'type': 'string', 'title': 'Provider'},
                    'cloud': {'type': 'string', 'title': 'Cloud', 'x-suggestions': ['aws', 'gcp', 'azure']},
                    'description': {'type': 'string', 'title': 'Description'},
                    'extends': {'type': 'string', 'title': 'Extends', 'x-suggestions': [s['name'] for s in shipped]},
                    'features': {'type': 'array', 'items': {'type': 'string'}, 'title': 'Features it provides'},
                    'recommends': {'type': 'array', 'items': {'type': 'string'},
                                   'title': 'Features it recommends (missing ones warn)'},
                    'bindings': {'type': 'object', 'title': 'Bindings (seam -> package.module:ClassName)',
                                 'propertyNames': {'enum': list(_bindings.SEAMS)},
                                 'additionalProperties': {'type': 'string', 'pattern': BINDING}},
                    'config': {'type': 'object', 'title': 'Config (key -> value or ${VAR} placeholder)',
                               'propertyNames': {'enum': list(_registered())}}}}},
        'scopes': {'label_pattern': SCOPE_LABEL, 'unscopable': sorted(UNSCOPABLE_KEYS),
                   'order': 'tenant overlay, then agent overlay, at the config layer'},
        'rules': RULES, 'presets': presets,
    }


# ---------------------------------------------------------------------------- checks
def _type_ok(kind: str, value: Any) -> bool:
    if kind == 'number':
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == 'integer':
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, {'string': str, 'boolean': bool, 'array': list, 'object': dict}[kind])


def _config_problems(config: Dict[str, Any], where: str, placeholders: bool,
                     unknown_kind: str = 'error') -> List[Dict[str, str]]:
    out = []
    prefix = config.get('io_config_prefix', E2A_CONFIG['io_config_prefix'].default)
    info = {k['key']: k for k in keys()}
    for key, value in config.items():
        path = f'{where}.{key}' if where else key
        if key in E2A_CONFIG and key not in info:          # registered by a project or a provider package
            continue
        if key not in E2A_CONFIG:
            if not key.startswith(prefix):
                rule = 'config.unknown_key' if unknown_kind == 'error' else 'profile.unknown_config_key'
                out.append({'path': path, 'rule': rule, 'kind': unknown_kind,
                            'message': 'not a registered config key' + (
                                '' if unknown_kind == 'error' else ': E2A ignores it')})
            continue
        if info[key].get('object'):
            if value is not None:
                out.append({'path': path, 'rule': 'config.object', 'kind': 'builder',
                            'message': 'an object: bind it in profile.bindings or set it in code'})
            continue
        if value is None or (placeholders and isinstance(value, str) and re.match(PLACEHOLDER, value)):
            continue
        if not _type_ok(info[key]['type'], value):
            out.append({'path': path, 'rule': 'config.type', 'kind': 'builder',
                        'message': f'expects {info[key]["type"]}'})
    return out


def check_profile(profile: Dict[str, Any]) -> List[Dict[str, str]]:
    out = []
    for f in ('name',) + (() if profile.get('extends') else ('provider',)):
        if not profile.get(f):
            out.append({'path': f, 'rule': 'profile.required', 'kind': 'error', 'message': 'required'})
    for f in sorted(set(profile) - _bindings._PROFILE_FIELDS):
        out.append({'path': f, 'rule': 'profile.unknown_field', 'kind': 'error', 'message': 'not a profile field'})
    if profile.get('extends') and profile['extends'] not in _bindings.available_profiles():
        out.append({'path': 'extends', 'rule': 'profile.extends', 'kind': 'error',
                    'message': f'no profile named {profile["extends"]!r}'})
    for seam, target in (profile.get('bindings') or {}).items():
        if seam not in _bindings.SEAMS:
            out.append({'path': f'bindings.{seam}', 'rule': 'profile.unknown_seam', 'kind': 'error',
                        'message': 'not a seam'})
        elif not (isinstance(target, str) and re.match(BINDING, target)):
            out.append({'path': f'bindings.{seam}', 'rule': 'profile.binding_format', 'kind': 'error',
                        'message': 'expects package.module:ClassName'})
    config = profile.get('config') or {}
    out += _config_problems(config, 'config', placeholders=True, unknown_kind='warning')
    for key, value in config.items():
        spec = E2A_CONFIG.get(key)
        if spec and spec.secret and value not in (None, '') and not (
                isinstance(value, str) and re.match(PLACEHOLDER, value.strip())):
            out.append({'path': f'config.{key}', 'rule': 'profile.literal_secret', 'kind': 'warning',
                        'message': 'a secret: use a ${VAR} placeholder'})
    return out


def check_config(config: Dict[str, Any]) -> List[Dict[str, str]]:
    out = _config_problems({k: v for k, v in config.items() if k != 'scopes'}, '', placeholders=False)
    for label, overlay in (config.get('scopes') or {}).items():
        path = f'scopes.{label}'
        if not re.match(SCOPE_LABEL, str(label)):
            out.append({'path': path, 'rule': 'scopes.label', 'kind': 'error',
                        'message': 'expects "tenant:<id>" or "agent:<name>"'})
        for key in sorted(overlay or {}):
            if key in UNSCOPABLE_KEYS:
                out.append({'path': f'{path}.{key}', 'rule': 'scopes.unscopable', 'kind': 'error',
                            'message': 'a scope may not set this key'})
            elif key not in E2A_CONFIG:
                out.append({'path': f'{path}.{key}', 'rule': 'scopes.unknown_key', 'kind': 'error',
                            'message': 'not a registered config key'})
        out += [p for p in _config_problems({k: v for k, v in (overlay or {}).items() if k in E2A_CONFIG}, path,
                                            placeholders=False)]
    return out


def check(kind: str, data: Dict[str, Any]) -> List[Dict[str, str]]:
    return check_profile(data) if kind == 'profile' else check_config(data)


def apply_example(data: Dict[str, Any], example: Dict[str, Any]) -> Dict[str, Any]:
    """A rule's example ("set" / "unset") applied to its preset's data. A "scopes.<label>[.<key>]" path
    splits on the first dot after the label, since a label holds a colon."""
    data = copy.deepcopy(data)
    for path, value in example.get('set', {}).items():
        head, _, rest = path.partition('.')
        if not rest:
            data[head] = value
            continue
        node = data.setdefault(head, {})
        if head == 'scopes':                                 # scopes.<label>[.<key>]; a label has a colon
            label, _, key = rest.partition('.')
            if key:
                node.setdefault(label, {})[key] = value
            else:
                node[label] = value
        else:
            node[rest] = value
    for path in example.get('unset', []):
        data.pop(path, None)
    return data


def _main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ['export']:
        text = json.dumps(document(), indent=2) + '\n'
        if len(args) > 1:
            Path(args[1]).write_text(text, encoding='utf-8')
        else:
            sys.stdout.write(text)
        return 0
    if args[:1] == ['check'] and len(args) == 3 and args[1] in ('profile', 'config'):
        problems = check(args[1], json.loads(Path(args[2]).read_text(encoding='utf-8')))
        for p in problems:
            print(f"{p['kind']}: {p['path']}: {p['message']} [{p['rule']}]")
        return 1 if any(p['kind'] == 'error' for p in problems) else 0
    print(__doc__.split('\n\n')[1])
    return 2


if __name__ == '__main__':
    sys.exit(_main())
