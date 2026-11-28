"""Offline experiment, not a production loader or a general OpenAPI resolver.

Usage: python3 scripts/prototype_openapi_assemble.py /path/to/source-directory
Fixed manifest.json: {"base":"base.json","paths":["p.json"],"schemas":["s.json"]}.
Each shard is an object mapping path or schema names to definitions. The base
retains everything else. Only manifest-named regular JSON files under the input
root are read. Source is assumed stable during assembly. On success stdout is
one newly allocated /var/tmp/.../bundle.json path; consumers must use *that*
path only after exit 0. No stable alias, overwritten file or network lookup.
"""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate key: {key}')
        result[key] = value
    return result


def bad_constant(value):
    raise ValueError(f'not JSON: {value}')


def source(root, name):
    if not isinstance(name, str) or not name or Path(name).suffix != '.json':
        raise ValueError(f'expected JSON file name: {name!r}')
    path = Path(name)
    if path.is_absolute() or '..' in path.parts:
        raise ValueError(f'outside input: {name}')
    current = root
    for part in path.parts:
        current /= part
        if current.is_symlink():
            raise ValueError(f'symlink not allowed: {name}')
    if not current.is_file():
        raise ValueError(f'not a regular file: {name}')
    data = json.loads(current.read_text(encoding='utf-8'), object_pairs_hook=unique,
                      parse_constant=bad_constant)
    if not isinstance(data, dict):
        raise ValueError(f'expected object: {name}')
    return data


def check_refs(value):
    if isinstance(value, list):
        for item in value:
            check_refs(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key in ('$ref', '$dynamicRef', 'operationRef') and not (
                isinstance(item, str) and item.startswith('#')
            ):
                raise ValueError(f'external reference: {item!r}')
            check_refs(item)


def assemble(root):
    manifest = source(root, 'manifest.json')
    if set(manifest) != {'base', 'paths', 'schemas'}:
        raise ValueError('expected manifest keys base, paths, schemas')
    doc = source(root, manifest['base'])
    groups = {'paths': doc['paths'], 'schemas': doc['components']['schemas']}
    for group, target in groups.items():
        if not isinstance(target, dict) or not isinstance(manifest[group], list):
            raise ValueError(f'invalid target or file list: {group}')
        for name in manifest[group]:
            for key, value in source(root, name).items():
                if key in target:
                    raise ValueError(f'duplicate {group} definition: {key}')
                if group == 'paths' and not key.startswith('/'):
                    raise ValueError(f'invalid path key: {key}')
                target[key] = value
    check_refs(doc)
    return (json.dumps(doc, sort_keys=True, ensure_ascii=False, indent=2,
                       allow_nan=False) + '\n').encode('utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    args = parser.parse_args()
    try:
        data = assemble(args.root.resolve(strict=True))
        # Never place an output inside a source tree, and never reuse a path.
        scratch = Path('/var/tmp').resolve(strict=True)
        if scratch.is_relative_to(args.root.resolve()):
            raise ValueError('input root contains scratch space')
        folder = Path(tempfile.mkdtemp(prefix='arch-oas-bundle-', dir=scratch))
        # Stage privately; no final name exists until every byte was written.
        output = folder / 'bundle.json'
        with tempfile.TemporaryDirectory(dir=folder) as staging:
            stage = Path(staging) / 'partial'
            stage.write_bytes(data)
            os.replace(stage, output)
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as exc:
        print(f'assembly failed: {exc}', file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == '__main__':
    sys.exit(main())
