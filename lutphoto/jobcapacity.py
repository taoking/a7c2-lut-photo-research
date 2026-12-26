"""Private whole-job allocation, made before auth; no USB or public entry.

The legacy 512-request profile is unchanged. Allocations are fixed to a checked
schedule and survive all channel replacements. Time is a hard ceiling, not a
claim about measured camera throughput.
"""
from dataclasses import dataclass
from . import captureprotocol as wire, captureauth
from .capturestore import Budget

AUTH_BYTES = 28 * captureauth.AUTH.size  # Two fixed seven-exchange handshakes.
SECONDS = 1200
EXIT_RESERVE = 30  # STOP <=5s and existing passive return <=20s.


@dataclass(frozen=True)
class _Allocation:
    schedule_sha256: str
    requests: int
    budget: Budget

    def material_check(self):
        self.material_timeout_ms()

    def material_timeout_ms(self):
        remaining = int((self.budget.deadline - self.budget.clock() - EXIT_RESERVE) * 1000)
        if remaining <= 0:
            raise TimeoutError('Whole-job material window expired; deadline is not renewed')
        return remaining


def _new_channel(archive, schedule, *, clock=None):
    from .jobrun import _Schedule
    if type(schedule) is not _Schedule:
        raise TypeError('Reviewed complete schedule required')
    ledger = schedule.ledger()
    requests = ledger['framed_request_bound']
    if not 1 <= requests <= 4096:
        raise ValueError('Whole-job request ceiling exceeded')
    options = {} if clock is None else {'clock': clock}
    budget = Budget(ledger['payload_bound'] + AUTH_BYTES, seconds=SECONDS, **options)
    channel = wire.OfflineChannel(archive, budget=budget)
    channel._job_allocation = _Allocation(schedule.digest(), requests, budget)
    # Conservative upload allowance for every request, all status words and
    # headers. Payload reads already share the exact Budget including auth.
    channel.wire_limit = (budget.limit + requests * (65536 + 64)
                          + ((budget.limit + wire.FRAME - 1) // wire.FRAME) * wire.HEADER.size)
    return channel


def _require(channel, schedule):
    value = getattr(channel, '_job_allocation', None)
    if (type(value) is not _Allocation or value.budget is not channel.budget
            or value.schedule_sha256 != schedule.digest()
            or value.requests != schedule.ledger()['framed_request_bound']
            or channel.calls or channel.feeds or channel.sequence != 1
            or channel.active or channel.blocked or channel.unknown or channel.exit_claimed
            or channel.budget.used not in (0, AUTH_BYTES)):
        raise ValueError('Fresh preallocated whole-job session required; never promote an existing session')
    value.material_check()
