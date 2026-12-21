"""Named demo scenarios used by the preset bar, the CLI and the expo script."""

from __future__ import annotations

from pydantic import BaseModel

from .faults import FaultRequest


class Scenario(BaseModel):
    name: str
    label: str
    description: str
    faults: list[FaultRequest] = []


SCENARIOS: dict[str, Scenario] = {s.name: s for s in [
    Scenario(name="clean", label="Clean",
             description="Clear every fault. The site should match the plan exactly."),
    Scenario(name="link_down", label="Link Down",
             description="AHU-1 stops answering Modbus requests.",
             faults=[FaultRequest(type="link_down", device="AHU-1")]),
    Scenario(name="duplicate_id", label="Duplicate ID",
             description="EF-2 was commissioned with EF-1's unit ID.",
             faults=[FaultRequest(type="duplicate_unit_id", device="EF-2", params={"unit_id": 3})]),
    Scenario(name="subnet_mismatch", label="Subnet Mismatch",
             description="FM-1 was addressed on the wrong subnet.",
             faults=[FaultRequest(type="subnet_mismatch", device="FM-1")]),
    Scenario(name="stale_data", label="Stale Data",
             description="RIO-1 answers polls but its values stopped updating.",
             faults=[FaultRequest(type="stale_polling", device="RIO-1")]),
    Scenario(name="out_of_range", label="Out of Range",
             description="EF-1 vibration reads far above its declared range.",
             faults=[FaultRequest(type="register_out_of_range", device="EF-1",
                                  params={"point": "vibration", "value": 9.5})]),
]}

#: The "Break Fix" button: first click injects this, second click clears it.
BREAK_FIX = FaultRequest(type="link_down", device="EF-2")
