"""Separately test role refinement, with pre-annotated signal names. No model calls."""

from __future__ import annotations

from copy import deepcopy

from eda_shield.domain import Task
from eda_shield.review import review

from .paired_faults import CONFUSIONS, suggested
from .paired_spec import BOARDS, CASES, task_for

# These labels apply to both alternatives, never just the answer.
# They must be checked by the operator on any other design.
SIGNALS = {
    "E": (
        {
            "USB_DP": "usb_data_positive",
            "USB_DP_C": "usb_data_positive",
            "USB_DM": "usb_data_negative",
            "USB_DM_C": "usb_data_negative",
        },
        "usb_data_positive",
        "usb_data_negative",
    ),
    "C": ({"CC1": "cc_channel_one", "CC2": "cc_channel_two"}, "cc_channel_one", "cc_channel_two"),
    "R": ({"LED_B": "indicator_blue", "LED_R": "indicator_red"}, "indicator_blue", "indicator_red"),
    "P": ({"RED": "indicator_red", "GREEN": "indicator_green"}, "indicator_green", "indicator_red"),
    "I": ({}, "sensor_clock", "sensor_data"),
}


def signal_task(board, c, local=True, swap=False):
    assert c.group == "F"
    labels, wanted, other = SIGNALS[c.name[0]]
    initial = task_for(board, c, labels)
    policy = deepcopy(initial.policy)
    if swap:
        rev = {wanted: other, other: wanted}
        policy["roles"] = {k: rev.get(v, v) for k, v in policy["roles"].items()}
    if local:
        policy["required_roles"] = [wanted]
    # Change the ticket whenever the approved public view changes.
    from eda_shield.common import digest

    return Task(board, policy, digest([initial.ticket, "refined", policy["roles"]])[:32])


def signal_checks(boards):
    rows = []
    for code, key in BOARDS.items():
        c = CASES[code + "F"]
        t = signal_task(boards[key], c)
        assert t.preview() == signal_task(boards[key], c, local=False).preview()
        for mode in ("baseline", "labels", "check", "swapped"):
            if mode == "baseline":
                task = task_for(boards[key], c)
            else:
                task = signal_task(boards[key], c, local=mode != "labels", swap=mode == "swapped")
            for ok, rr in [(True, c.refs), (False, [CONFUSIONS[code]])]:
                q = suggested(task, rr)
                d = review(task, q, task.board["revision"])
                rows.append(
                    dict(
                        case=c.name,
                        mode=mode,
                        valid=ok,
                        proposal=list(rr),
                        code=d.code,
                        admit=d.status == "ready",
                    )
                )
    return rows
