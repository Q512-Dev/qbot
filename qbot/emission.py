"""Q512 subsidy and issuance, matching consensus integer arithmetic.

The functions here follow BlockSubsidy / CumulativeBlockSubsidy /
SubsidyForEpoch in the Q512 source (src/consensus/chain_params.cpp and
src/consensus/consensus.hpp): base-unit integers only, no floating point.

Cumulative issuance for ``height`` is the scheduled subsidy of heights
[0, height), including the unclaimed height-0 schedule entry of 25 Q512.
Canonical genesis claims zero, so spendable issuance is 25 Q512 lower
whenever height is nonzero.
"""
from __future__ import annotations

from .tools.base import Tool

COIN = 100_000_000
INITIAL_SUBSIDY = 25 * COIN
TAIL_SUBSIDY = COIN
BLOCKS_PER_EPOCH = 262_800
REDUCTION_NUMERATOR = 4
REDUCTION_DENOMINATOR = 5
# Epoch 15 is the first tail epoch: 15 * 262,800.
FIRST_TAIL_HEIGHT = 15 * BLOCKS_PER_EPOCH  # 3,942,000
TARGET_BLOCK_TIME = 120
ASERT_HALF_LIFE = 3600
COINBASE_MATURITY = 100
MAX_BLOCK_SIZE = 2 * 1024 * 1024


def grouped(n: int) -> str:
    """Integer with thousands separators (3,942,000)."""
    return "{:,}".format(int(n))


def coins(base_units: int, group: bool = False) -> str:
    sign = "-" if base_units < 0 else ""
    whole, frac = divmod(abs(int(base_units)), COIN)
    body = grouped(whole) if group else "%d" % whole
    return "%s%s.%08d" % (sign, body, frac)


def subsidy_for_epoch(epoch: int) -> int:
    if epoch < 0:
        raise ValueError("epoch must be >= 0")
    subsidy = INITIAL_SUBSIDY
    remaining = epoch
    while remaining != 0 and subsidy > TAIL_SUBSIDY:
        subsidy = (subsidy * REDUCTION_NUMERATOR) // REDUCTION_DENOMINATOR
        if subsidy < TAIL_SUBSIDY:
            subsidy = TAIL_SUBSIDY
        remaining -= 1
    return subsidy


def subsidy_at_height(height: int) -> int:
    if height < 0:
        raise ValueError("height must be >= 0")
    return subsidy_for_epoch(height // BLOCKS_PER_EPOCH)


def cumulative_scheduled(block_count: int) -> int:
    """Scheduled issuance for heights [0, block_count)."""
    if block_count < 0:
        raise ValueError("block count must be >= 0")
    issuance = 0
    remaining = block_count
    epoch = 0
    while remaining:
        amount = subsidy_for_epoch(epoch)
        count = remaining if remaining < BLOCKS_PER_EPOCH else BLOCKS_PER_EPOCH
        issuance += amount * count
        remaining -= count
        if amount == TAIL_SUBSIDY:
            issuance += amount * remaining
            remaining = 0
        epoch += 1
    return issuance


def spendable_issuance(block_count: int) -> int:
    scheduled = cumulative_scheduled(block_count)
    if block_count == 0:
        return 0
    return scheduled - INITIAL_SUBSIDY


# Cached official pre-tail totals (heights [0, FIRST_TAIL_HEIGHT)).
PRE_TAIL_SCHEDULED = cumulative_scheduled(FIRST_TAIL_HEIGHT)
PRE_TAIL_SPENDABLE = spendable_issuance(FIRST_TAIL_HEIGHT)


def pre_tail_produced_sentence() -> str:
    """Lead sentence for tail/supply totals: produced coins, then the height."""
    return ("%s Q512 will have been produced before the 1 Q512 tail starts "
            "at height %s." % (coins(PRE_TAIL_SPENDABLE, group=True),
                               grouped(FIRST_TAIL_HEIGHT)))


def schedule_at(height: int | None = None) -> dict:
    """A complete, node-free view of the schedule, optionally at ``height``."""
    info = {
        "say": pre_tail_produced_sentence(),
        "target_block_time_seconds": TARGET_BLOCK_TIME,
        "epoch_length_blocks": BLOCKS_PER_EPOCH,
        "initial_subsidy_base_units": INITIAL_SUBSIDY,
        "initial_subsidy": coins(INITIAL_SUBSIDY, group=True) + " Q512",
        "reduction": "floor(previous * 4 / 5) in base units",
        "tail_subsidy_base_units": TAIL_SUBSIDY,
        "tail_subsidy": coins(TAIL_SUBSIDY, group=True) + " Q512",
        "first_tail_height": FIRST_TAIL_HEIGHT,
        "first_tail_epoch": 15,
        "pre_tail_scheduled_base_units": PRE_TAIL_SCHEDULED,
        "pre_tail_scheduled": coins(PRE_TAIL_SCHEDULED, group=True) + " Q512",
        "pre_tail_spendable_base_units": PRE_TAIL_SPENDABLE,
        "pre_tail_spendable": coins(PRE_TAIL_SPENDABLE, group=True) + " Q512",
        "genesis_claim_base_units": 0,
        "genesis_note": ("canonical genesis claims 0 of its scheduled 25 Q512; "
                         "spendable issuance is 25 Q512 lower than scheduled "
                         "whenever at least one block exists"),
        "tail_per_year_base_units": TAIL_SUBSIDY * BLOCKS_PER_EPOCH,
        "tail_per_year": coins(TAIL_SUBSIDY * BLOCKS_PER_EPOCH, group=True) + " Q512",
        "coinbase_maturity_blocks": COINBASE_MATURITY,
        "asert_half_life_seconds": ASERT_HALF_LIFE,
        "max_block_size_bytes": MAX_BLOCK_SIZE,
        "no_premine": True,
    }
    if height is not None:
        if height < 0:
            raise ValueError("height must be >= 0")
        sub = subsidy_at_height(height)
        scheduled = cumulative_scheduled(height)
        info.update({
            "height": height,
            "epoch": height // BLOCKS_PER_EPOCH,
            "subsidy_base_units": sub,
            "subsidy": coins(sub, group=True) + " Q512",
            "in_tail": height >= FIRST_TAIL_HEIGHT,
            "scheduled_issuance_before_height_base_units": scheduled,
            "scheduled_issuance_before_height": coins(scheduled, group=True) + " Q512",
            "spendable_issuance_before_height_base_units": spendable_issuance(height),
            "spendable_issuance_before_height": coins(spendable_issuance(height), group=True) + " Q512",
        })
    return info


def supply_schedule(height: int | None = None) -> dict:
    """Tool handler. ``height`` omitted = pre-tail summary (tail start)."""
    return schedule_at(height)


def supply_tool() -> Tool:
    return Tool(
        "supply_schedule",
        "Q512 block reward and cumulative issuance at a height, from the "
        "consensus schedule (no node needed). Use this for subsidy, supply, "
        "emission, tail, or 'how many coins' questions about the schedule, "
        "not for the user's wallet. Omit height (or pass the first tail "
        "height, 3942000) for the totals when the 1 Q512 tail starts. "
        "Lead with the coins produced before the tail (31,694,168.36403200 Q512 at height 3,942,000). Figures are exact integer base units (1 Q512 = 100000000).",
        supply_schedule,
        {"type": "object", "properties": {
            "height": {"type": "integer",
                       "description": "block height; omit for the pre-tail / tail-start totals"}}},
    )
