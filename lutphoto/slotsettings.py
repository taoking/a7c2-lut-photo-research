"""Internal single-slot settings phase on an already owned J1 session.

Pinned QAQLeonard unit/save semantics, complete readbacks and local observer.
No USB discovery, authentication, CLI, installer, WBI or automatic recovery.
This phase is not the outer authorization/physical identity/exit coordinator.
"""
from dataclasses import dataclass, replace
import json

from . import captureidentity, runtimebinding, settingsplan as s, slotio, workerbuild, workerinvoke
from .capturestore import Store, encoded

w = s.w
PHASES = ('forward', 'reverse', 'reverse_before_program')


@dataclass(frozen=True)
class _Plan:
    phase: str
    slot: int
    binding: dict
    units: list
    properties: dict
    property_chips: dict
    files: dict
    snapshot_sizes: dict
    before: dict
    after: dict
    identity: dict
    save_required: bool
    program_state: str

    @property
    def request_bound(self):
        # 2*(70 file selects+reads), 3*(22 properties+2 snapshots), two
        # observer bounds including all-file cleanup prechecks,
        # four surrounding snapshots and nine pre-reads. Each cleanup may
        # need one extra select/remove pair for a still-owned trigger file.
        return (365 + 2 * workerinvoke.request_bound('observe')
                + 2 * sum(row['write_required'] for row in self.units) + int(self.save_required))

    @property
    def payload_bound(self):
        return (2 * sum(row['bytes'] for row in self.files.values())
                + 5 * sum(self.snapshot_sizes.values())
                + 4 * sum(self.properties.values()) + 2 * 8 * 1024 * 1024)


def _plan(policy, inputs, review, binding, phase):
    if type(phase) is not str or phase not in PHASES:
        raise ValueError('Explicit known settings phase required')
    contract, source, target = s._build(policy, inputs, review, binding)
    reverse = phase != 'forward'
    actions = contract['reverse' if reverse else 'forward']
    before, after = (target, source) if reverse else (source, target)
    descriptor = s.b.p._descriptor_bindings(inputs.ap, [review.report['selected_slot']], policy)
    base, _ = runtimebinding._selected(review.report['selected_slot'])
    if descriptor.fields[0].key != base:
        raise ValueError('Selected descriptor and fixed runtime base differ')
    chips = {field.key: 'AP' for field in descriptor.fields}
    chips.update({key: 'AP' for key in descriptor.references})
    chips[base + 1] = 'AP'
    chips.update({key: 'CP' for key in s.c.devicesettings.PROTECTED})
    properties = {key: len(before['ram'][chip][key].data) for key, chip in chips.items()}
    if len(chips) != 22 or len(actions['units']) != 9:
        raise ValueError('Nine units, companion, eight ST references and four CP properties required')
    for state in ('ram', 'saved'):
        # Reject non-ST before any phase operation, including native staging.
        runtimebinding.array_transition(before[state], before[state], review.report['selected_slot'])
        runtimebinding.array_transition(after[state], after[state], review.report['selected_slot'])
    program_state = 'target' if phase == 'reverse' else 'source'
    ap, cp = (review.programs['AP'], review.programs['CP']) if program_state == 'target' else (inputs.ap, inputs.cp)
    raw_files = {'appFw.so': ap, 'cpapp-b.bin': cp, **review.resources}
    files = {name: {'bytes': len(raw), 'sha256': w.sha(raw)} for name, raw in raw_files.items()}
    identity = captureidentity.from_snapshot(inputs.ram, model=captureidentity.MODEL)
    captureidentity.require_match(captureidentity.from_snapshot(inputs.saved, model=captureidentity.MODEL), identity)
    return _Plan(phase, review.report['selected_slot'], binding, actions['units'], properties, chips,
                 files, {state: len(getattr(inputs, state)) for state in ('ram', 'saved')},
                 before, after, identity, actions['save_required'], program_state)


def _artifacts(plan, artifacts):
    if type(artifacts) is not tuple or len(artifacts) != 2:
        raise ValueError('Two separately built observations required')
    contracts = []
    for artifact in artifacts:
        if type(artifact) is not workerbuild._Built or artifact.kind != 'observe':
            raise ValueError('Immutable checked observer required')
        contract = artifact.check()
        if (json.loads(artifact.binding) != plan.binding or contract['slot'] != plan.slot
                or contract.get('program_state') != plan.program_state
                or contract['AP_sha256'] != plan.files['appFw.so']['sha256']
                or contract['CP_sha256'] != plan.files['cpapp-b.bin']['sha256']
                or contract['AP_bytes'] != plan.files['appFw.so']['bytes']):
            raise ValueError('Observer differs from complete phase program/bundle binding')
        contracts.append(contract)
    if contracts[0]['nonce'] == contracts[1]['nonce'] or artifacts[0].blob == artifacts[1].blob:
        raise ValueError('Distinct native observation builds required')


def _decode(raw, properties, plan, expected_identity, roles=None):
    if type(raw) is not bytes:
        raise ValueError('Complete immutable observation required')
    identity = captureidentity.from_snapshot(raw, model=expected_identity['model'])
    captureidentity.require_match(identity, expected_identity)
    captureidentity.require_match(identity, plan.identity)
    images = s.bk4.parse_snapshot(raw)
    candidates = []
    for mapping in ({'AP': 0, 'CP': 1}, {'AP': 1, 'CP': 0}):
        if roles is not None and mapping != roles:
            continue
        full = {chip: dict(images[index].records) for chip, index in mapping.items()}
        if all(key in full[chip] and (properties is None or full[chip][key].data == properties[key])
               for key, chip in plan.property_chips.items()):
            candidates.append((full, mapping))
    if len(candidates) != 1:
        raise ValueError('Snapshot and independent property API roles are absent or ambiguous')
    return candidates[0]


def _compare(expected, actual, *, complete):
    for state in ('ram', 'saved'):
        result = s._check_snapshot(expected[state], actual[state])
        if complete and result['outside_scope_changed_properties']:
            raise ValueError('A property outside the selected scope changed during this phase')


def _save_safe(plan, maps):
    if plan.save_required:
        s.c.devicesettings.require_save_preserves_unsaved(
            s._decoded(s._scope(maps['ram'])), s._decoded(s._scope(maps['saved'])),
            {row['key'] for row in plan.units})


def _checkpoint(io, plan, expected_identity, *, roles=None, properties=True):
    ram, saved = io.snapshot('ram'), io.snapshot('saved')
    if (len(ram), len(saved)) != (plan.snapshot_sizes['ram'], plan.snapshot_sizes['saved']):
        raise ValueError('Snapshot length differs from frozen phase extent')
    values = {key: io.property(key) for key in plan.properties} if properties else None
    full, chosen = _decode(ram, values, plan, expected_identity, roles)
    stored, saved_roles = _decode(saved, None, plan, expected_identity, chosen)
    if chosen != saved_roles:
        raise ValueError('RAM and saved role correspondence differs')
    return {'ram': full, 'saved': stored}, chosen


def _files(io, plan):
    for name, expected in plan.files.items():
        if io.file(name) != expected:
            raise ValueError('Complete program/resource readback differs: ' + name)


def _expected(before, units, *, saved):
    result = {state: {chip: dict(rows) for chip, rows in full.items()} for state, full in before.items()}
    for row in units:
        for state in (('ram', 'saved') if saved else ('ram',)):
            value = result[state]['AP'][row['key']]
            result[state]['AP'][row['key']] = replace(value, data=bytes.fromhex(row['target']))
    return result


class SettingsStopped(ValueError):
    def __init__(self, facts):
        self.facts = facts
        super().__init__('Settings phase stopped; preserve evidence, no retry or automatic restore')


def _execute(io, plan, store, expected_identity, artifacts, *, baseline=None, runtime_expected=None):
    """Private sequential core; tests substitute IO, never the hardware entry."""
    facts = {'schema': 'a7c2-single-slot-settings-phase/1', 'phase': plan.phase, 'slot': plan.slot,
             'settings_write_attempted': False, 'settings_save_attempted': False,
             'settings_phase_checked': False, 'protocol_outcome_unknown': False,
             'physical_role_origin_verified': False, 'outer_authorization_verified': False,
             'restore_verified': False, 'camera_installation_complete': False}
    try:
        captureidentity.require_match(plan.identity, expected_identity)
        _artifacts(plan, artifacts)
        store.event('SETTINGS_PHASE_BEGIN', binding=plan.binding, phase=plan.phase,
                    request_bound=plan.request_bound, program_state=plan.program_state)
        _files(io, plan)
        initial, roles = _checkpoint(io, plan, expected_identity)
        _compare(plan.before, initial, complete=False)
        if baseline is not None:
            _compare(baseline, initial, complete=True)
        _save_safe(plan, initial)
        for state in ('ram', 'saved'):
            runtimebinding.array_transition(initial[state], initial[state], plan.slot)
        observation = io.observe(artifacts[0], 'observe-before')
        if runtime_expected is not None:
            for key in ('runtime_already_ST', 'bases', 'current', 'pid', 'base'):
                if observation['report'][key] != runtime_expected[key]:
                    raise ValueError('Runtime changed since whole-job entry')
        around, _ = _checkpoint(io, plan, expected_identity, roles=roles, properties=False)
        _compare(initial, around, complete=True)
        if not observation['report']['runtime_already_ST']:
            raise ValueError('Runtime base must already be ST')
        store.event('SETTINGS_PREFLIGHT_CHECKED', roles=roles, independent_properties=len(plan.properties))
        io.enable_mutations()
        for row in plan.units:
            key, target = row['key'], bytes.fromhex(row['target'])
            if io.property(key) != bytes.fromhex(row['before_ram']):
                raise ValueError('Immediate selected property precondition differs')
            if row['write_required']:
                store.event('SETTINGS_WRITE_INTENT', key=key, target=target.hex())
                facts['settings_write_attempted'] = True
                io.write(key, target)
                if io.property(key) != target:
                    raise ValueError('Selected property write readback differs')
                store.event('SETTINGS_WRITE_CHECKED', key=key)
        pending, _ = _checkpoint(io, plan, expected_identity, roles=roles)
        _compare(_expected(initial, plan.units, saved=False), pending, complete=True)
        _save_safe(plan, pending)
        if plan.save_required:
            store.event('SETTINGS_SAVE_INTENT', subsystem=0x02cf)
            facts['settings_save_attempted'] = True
            io.save()
            store.event('SETTINGS_SAVE_REPLY_CHECKED')
        final, _ = _checkpoint(io, plan, expected_identity, roles=roles)
        _compare(_expected(initial, plan.units, saved=True), final, complete=True)
        _compare(plan.after, final, complete=False)
        after = io.observe(artifacts[1], 'observe-after')
        around, _ = _checkpoint(io, plan, expected_identity, roles=roles, properties=False)
        _compare(final, around, complete=True)
        # Settings-only phase must not change any native base, selection or AP
        # process. Reports themselves are parsed and nonce-bound by invocation.
        for key in ('runtime_already_ST', 'bases', 'current', 'pid', 'base'):
            if observation['report'][key] != after['report'][key]:
                raise ValueError('Native state/process changed across settings phase')
        _files(io, plan)
        for name, info in tuple(store.documents.items()):
            store.verify(name, info)
        facts.update(settings_phase_checked=True, api_snapshot_roles=roles,
                     complete_program_resource_readback_checked=True,
                     selected_RAM_saved_and_API_checked=True, unselected_phase_properties_checked=True,
                     excluded_diagnostic_value='02cf0b6e')
        store.put('result.private.json', encoded(facts))
        store.event('SETTINGS_PHASE_CHECKED')
        return facts
    except BaseException as error:
        facts['settings_phase_checked'] = False
        # Once a mutation was attempted, a failure remains unresolved even if
        # its transport reply was complete. Never infer rollback from a reply.
        facts['protocol_outcome_unknown'] = bool(io.unknown or facts['settings_write_attempted'] or facts['settings_save_attempted'])
        io.stop(unknown=facts['protocol_outcome_unknown'])
        try:
            store.event('SETTINGS_PHASE_STOPPED', error_type=type(error).__name__, facts=facts)
        except BaseException:
            pass
        raise SettingsStopped(facts) from error


def _run_on_port(port, archive, bundle, directory, *, phase, expected_identity, observers):
    """Borrow the exact owned authenticated port; outer authorization required.

    A consumed phase cannot be replayed on the port, including after failure.
    All counters, budgets and the deadline are inherited without renewal.
    """
    with s.b._open_bundle(archive, bundle) as (policy, inputs, review, binding):
        plan = _plan(policy, inputs, review, binding, phase)
        _artifacts(plan, observers)
        captureidentity.require_match(plan.identity, expected_identity)
    key = (w.sha(encoded(binding)), phase)
    claimed = getattr(port, '_settings_phases', set())
    if key in claimed:
        raise ValueError('Settings phase already claimed; no replay')
    channel = port.channel
    slotio.wire.OfflineChannel._check(channel)
    if channel.calls + plan.request_bound > channel.request_capacity():
        raise ValueError('Insufficient remaining request count for complete settings phase')
    if channel.budget.used + plan.payload_bound > channel.budget.limit:
        raise ValueError('Insufficient remaining payload budget for complete settings phase')
    slotio.wire.OfflineChannel._check(channel,plan.payload_bound + plan.request_bound * 2048)
    store = Store(directory, events_limit=1024)
    io = result = None
    try:
        store.require_space(plan.payload_bound + 32 * 1024 * 1024)
        io = slotio._OwnedIO(port, plan, store, archive)
        port._settings_phases = claimed | {key}
        result = _execute(io, plan, store, expected_identity, observers)
        store.close()
        return result
    except BaseException:
        if io is not None:
            io.stop(unknown=bool(result and (result['settings_write_attempted'] or result['settings_save_attempted'])))
        raise
    finally:
        store.close()
