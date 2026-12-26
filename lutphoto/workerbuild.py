"""Save verified program/name workers for one private bundle, without USB.

Fixed QAQLeonard/ma1co/ajalt C and existing ABI/ELF checks remain authoritative.
Artifacts are build evidence, not installation authorization. See ACKNOWLEDGEMENTS.
"""
from dataclasses import dataclass, field
import json
from pathlib import Path
import sys

from . import nameworker as names, programworker as program, workercontracts as w
from .capturestore import Store, encoded


@dataclass(frozen=True)
class _Built:
    kind: str
    blob: bytes = field(repr=False)
    contract: bytes = field(repr=False)
    binding: bytes = field(repr=False)
    build: bytes = field(repr=False)

    def check(self):
        if self.kind not in ('program', 'names', 'observe', 'boot', 'wbi') or type(self.blob) is not bytes or not 0 < len(self.blob) <= 65536:
            raise ValueError('Bounded compiled worker required')
        build = json.loads(self.build)
        if build['sha256'] != w.sha(self.blob) or build['bytes'] != len(self.blob):
            raise ValueError('Compiled worker changed')
        if build['compile_time_ABI_assertions_passed'] is not True or build['target_code_executed'] is not False:
            raise ValueError('Inspected non-executed artifact required')
        contract = json.loads(self.contract)
        binding = json.loads(self.binding)
        for key in ('bundle_manifest_sha256', 'target_review_sha256'):
            w.hash_bytes(binding[key])
        if self.kind in ('boot','wbi'):
            from . import reloadstate
            reloadstate._contract(contract,self.kind)
            keys = ('observer_source_sha256','probe_source_sha256','model_source_sha256','ranges_header_sha256') if self.kind=='boot' else ('native_source_sha256',)
            if (build['contract_sha256']!=w.sha(self.contract) or build['binding_sha256']!=w.sha(self.binding)
                    or build['manifest_header_sha256']!=contract['header_sha256']
                    or any(build[k]!=contract[k] for k in keys)):
                raise ValueError('Reload component build and contract differ')
        elif self.kind == 'observe':
            from . import runtimeobserve
            runtimeobserve._contract(contract)
            if (build['contract_sha256'] != w.sha(self.contract) or build['binding_sha256'] != w.sha(self.binding)
                    or build['manifest_header_sha256'] != contract['header_sha256']
                    or any(build[k] != contract[k] for k in ('observer_source_sha256', 'probe_source_sha256'))):
                raise ValueError('Observer build and bound contract differ')
        elif contract['schema'] != ('a7c2-table-worker-contract/1' if self.kind == 'program'
                                   else 'a7c2-offline-names-worker-contract/1'):
            raise ValueError('Worker contract differs')
        return contract


def build(archive, bundle, directory):
    """Build both workers under the bundle's shared reader; exclusive new output.

    Returns report and immutable in-memory artifacts. No loader, enumeration,
    authentication, device handle, or camera operation is constructed here.
    """
    output, source = Path(directory).absolute(), Path(bundle).absolute()
    if source != source.resolve(strict=True):
        raise ValueError('Canonical source bundle path required before output creation')
    if output == source or source in output.parents or output in source.parents:
        raise ValueError('New build directory must be separate from the source bundle')
    store = Store(directory)
    try:
        store.require_space(4 * 1024 * 1024)
        built, entries = {}, {}
        with program.b._open_bundle(archive, bundle) as (policy, inputs, review, binding):
            pin, sources = program._sources(archive, policy)
            program_header, program_contract = program._metadata(review)
            names_header, names_contract = names._metadata(inputs, review, binding)
            for kind, header, contract in (('program', program_header, program_contract),
                                            ('names', names_header, names_contract)):
                if contract is None:
                    continue
                store.event('COMPILE_INTENT', kind=kind, binding=binding, header_sha256=w.sha(header))
                options = {'expected_windows': contract['window_writes']} if kind == 'program' else {}
                report, raw = w._compile_payload(sources, kind, header, **options)
                artifact = _Built(kind, raw, encoded(contract), encoded(binding), encoded(report))
                artifact.check()
                entries[kind] = {
                    'payload': store.put('source/' + kind + '.elf', raw, limit=65536),
                    'contract': store.put('evidence/' + kind + '-contract.json', artifact.contract),
                    'build': report,
                }
                built[kind] = artifact
                store.event('COMPILE_VERIFIED', kind=kind, payload=entries[kind]['payload'])
            result = {'schema': 'a7c2-private-worker-build/1', **binding,
                      'commit': pin['commit'], 'archive_sha256': pin['archive_sha256'], 'workers': entries,
                      'phase': 'WORKERS_BUILT_OFFLINE', 'payloads_retained': True,
                      'device_operations_enabled': False, 'actual_execution_verified': False,
                      'restore_verified': False, 'installation_authorized': False}
        # Reader final checks must finish before publishing a completed build.
        for name, info in tuple(store.documents.items()):
            store.verify(name, info)
        store.put('build.private.json', encoded(result))
        store.event('BUILD_COMPLETE', workers=sorted(built))
    finally:
        store.close()
    return result, built


def main(argv=None):
    parser = program.b.t._Parser(description=__doc__, allow_abbrev=False)
    for name in ('archive', 'bundle', 'directory'):
        parser.add_argument('--' + name, required=True)
    try:
        args = parser.parse_args(argv)
    except program.b.t._Arguments:
        print('Offline worker build rejected: INVALID_ARGUMENTS', file=sys.stderr)
        return 2
    try:
        result, _ = build(args.archive, args.bundle, args.directory)
        summary = encoded({'phase': result['phase'], 'workers': sorted(result['workers']),
                           'device_operations_enabled': False}).decode()
        if sys.stdout.write(summary) != len(summary):
            raise OSError('Incomplete output')
        sys.stdout.flush()
        return 0
    except Exception as error:
        print('Offline worker build rejected: ' + type(error).__name__, file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
