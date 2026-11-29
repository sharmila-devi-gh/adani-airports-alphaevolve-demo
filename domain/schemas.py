"""Immutable domain schemas for the Adani Airports AlphaEvolve Demo.

Covers both coupled airside optimizers:
  1. Wave-1 Slot Feasibility & Alternative-Slot Optimizer (`Score` domain)
  2. Close-Behind Unified Stand & Gate Allocation Optimizer (`RMS`/`GMS`/`Aviio` domain)

Pure Python 3 standard library only so schemas can be imported safely inside
AlphaEvolve seed programs, deterministic evaluators, MCP servers, and UI apps.
"""

from __future__ import annotations

import json
import pathlib
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple

ICAO_RANK: Dict[str, int] = {"B": 1, "C": 2, "E": 3, "F": 4}
HEAVY_ICAO_CODES = frozenset({"E", "F"})
VALID_SECTORS = frozenset({"DOM", "INT", "SWING"})
VALID_FLIGHT_SECTORS = frozenset({"DOM", "INT"})
VALID_SLOT_STATUSES = frozenset({"APPROVED", "SHIFTED", "REJECTED"})

CONFIGS_DIR = pathlib.Path(__file__).resolve().parent / "configs"


def format_hhmm(minute_of_day: int) -> str:
    """Convert integer minutes from 00:00 (may exceed 1440 for next day) to HH:MM."""
    mins = int(minute_of_day) % 1440
    return f"{mins // 60:02d}:{mins % 60:02d}"


def is_heavy(icao_code: str) -> bool:
    """Return True for widebody aircraft (ICAO Code E or F)."""
    return icao_code in HEAVY_ICAO_CODES


def icao_fits(aircraft_code: str, stand_max_code: str) -> bool:
    """Return True iff aircraft wingspan/code fits within stand max ICAO code."""
    return ICAO_RANK[aircraft_code] <= ICAO_RANK[stand_max_code]


def sector_compatible(flight_sector: str, stand_sector: str) -> bool:
    """Return True iff flight sector (DOM/INT) is allowed on stand sector."""
    return stand_sector == "SWING" or stand_sector == flight_sector


# ---------------------------------------------------------------------------
# Airport Config Pack Schemas (NMIA / CSMIA / Multi-Airport Config Packs)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RunwayConfig:
    runway_count: int
    declared_atm_per_hour: int
    declared_atm_per_15min: int
    min_separation_standard_min: int
    min_separation_heavy_behind_min: int
    curfew_windows_min: Tuple[Tuple[int, int], ...] = ()

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RunwayConfig":
        return cls(
            runway_count=int(data["runway_count"]),
            declared_atm_per_hour=int(data["declared_atm_per_hour"]),
            declared_atm_per_15min=int(data["declared_atm_per_15min"]),
            min_separation_standard_min=int(data["min_separation_standard_min"]),
            min_separation_heavy_behind_min=int(data["min_separation_heavy_behind_min"]),
            curfew_windows_min=tuple((int(w[0]), int(w[1])) for w in data.get("curfew_windows_min", [])),
        )


@dataclass(frozen=True)
class TerminalConfig:
    dom_pax_per_hour: int
    int_pax_per_hour: int
    remote_bus_transfer_penalty_min: int
    same_pier_walk_min: int
    adjacent_pier_walk_min: int
    cross_terminal_walk_min: int

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TerminalConfig":
        return cls(
            dom_pax_per_hour=int(data["dom_pax_per_hour"]),
            int_pax_per_hour=int(data["int_pax_per_hour"]),
            remote_bus_transfer_penalty_min=int(data["remote_bus_transfer_penalty_min"]),
            same_pier_walk_min=int(data["same_pier_walk_min"]),
            adjacent_pier_walk_min=int(data["adjacent_pier_walk_min"]),
            cross_terminal_walk_min=int(data["cross_terminal_walk_min"]),
        )


@dataclass(frozen=True)
class TurnaroundRules:
    min_turn_by_icao_min: Dict[str, int]
    stand_buffer_standard_min: int
    stand_buffer_widebody_min: int
    swing_sector_changeover_min: int
    mars_lock_buffer_min: int
    tow_duration_min: int

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TurnaroundRules":
        return cls(
            min_turn_by_icao_min={k: int(v) for k, v in data["min_turn_by_icao_min"].items()},
            stand_buffer_standard_min=int(data["stand_buffer_standard_min"]),
            stand_buffer_widebody_min=int(data["stand_buffer_widebody_min"]),
            swing_sector_changeover_min=int(data["swing_sector_changeover_min"]),
            mars_lock_buffer_min=int(data["mars_lock_buffer_min"]),
            tow_duration_min=int(data["tow_duration_min"]),
        )


@dataclass(frozen=True)
class StandSpec:
    stand_id: str
    gate_id: str
    pier: str
    is_contact: bool
    sector: str  # DOM | INT | SWING
    max_icao_code: str  # B | C | E | F
    mars_group: Optional[str] = None
    mars_role: str = "NONE"  # NONE | WIDEBODY | NARROWBODY
    mars_conflicts_with: Tuple[str, ...] = ()
    vip_capable: bool = False

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StandSpec":
        return cls(
            stand_id=str(data["stand_id"]),
            gate_id=str(data["gate_id"]),
            pier=str(data["pier"]),
            is_contact=bool(data["is_contact"]),
            sector=str(data["sector"]),
            max_icao_code=str(data["max_icao_code"]),
            mars_group=data.get("mars_group"),
            mars_role=str(data.get("mars_role", "NONE")),
            mars_conflicts_with=tuple(str(x) for x in data.get("mars_conflicts_with", [])),
            vip_capable=bool(data.get("vip_capable", False)),
        )


@dataclass(frozen=True)
class AirportConfig:
    airport_code: str
    airport_name: str
    role: str
    timezone: str
    runway: RunwayConfig
    terminal: TerminalConfig
    turnaround_rules: TurnaroundRules
    airline_pier_preferences: Dict[str, Tuple[str, ...]]
    stands: Tuple[StandSpec, ...]

    @property
    def stand_map(self) -> Dict[str, StandSpec]:
        return {s.stand_id: s for s in self.stands}

    @property
    def widebody_capable_count(self) -> int:
        return sum(1 for s in self.stands if is_heavy(s.max_icao_code))

    @property
    def max_simultaneous_narrowbody_slots(self) -> int:
        """Maximum simultaneous aircraft when all MARS groups operate in twin-narrowbody mode."""
        return sum(1 for s in self.stands if s.mars_role != "WIDEBODY")

    def transfer_time_min(self, from_stand_id: str, to_stand_id: str) -> int:
        """Deterministic passenger walk + bus transfer time between two stands."""
        s_map = self.stand_map
        s1 = s_map[from_stand_id]
        s2 = s_map[to_stand_id]
        if s1.stand_id == s2.stand_id:
            return 2

        bus_penalty = 0
        if not s1.is_contact:
            bus_penalty += self.terminal.remote_bus_transfer_penalty_min
        if not s2.is_contact:
            bus_penalty += self.terminal.remote_bus_transfer_penalty_min

        if s1.pier == s2.pier:
            base = self.terminal.same_pier_walk_min
        elif s1.pier.startswith("T1") != s2.pier.startswith("T1"):
            base = self.terminal.cross_terminal_walk_min
        elif s1.pier.startswith("REMOTE") or s2.pier.startswith("REMOTE"):
            base = self.terminal.adjacent_pier_walk_min
        else:
            # Adjacent piers within same terminal complex (e.g., PIER_A <-> PIER_B)
            piers = sorted({s1.pier, s2.pier})
            if piers == ["PIER_A", "PIER_C"]:
                base = self.terminal.cross_terminal_walk_min
            else:
                base = self.terminal.adjacent_pier_walk_min
        return base + bus_penalty

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AirportConfig":
        return cls(
            airport_code=str(data["airport_code"]),
            airport_name=str(data["airport_name"]),
            role=str(data["role"]),
            timezone=str(data["timezone"]),
            runway=RunwayConfig.from_dict(data["runway"]),
            terminal=TerminalConfig.from_dict(data["terminal"]),
            turnaround_rules=TurnaroundRules.from_dict(data["turnaround_rules"]),
            airline_pier_preferences={
                k: tuple(str(p) for p in v) for k, v in data.get("airline_pier_preferences", {}).items()
            },
            stands=tuple(StandSpec.from_dict(s) for s in data["stands"]),
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def load_airport_config(airport_code: str) -> AirportConfig:
    """Load an AirportConfig pack by code (`NMIA` or `CSMIA`)."""
    filename = f"{airport_code.lower()}_config.json"
    path = CONFIGS_DIR / filename
    if not path.is_file():
        raise FileNotFoundError(f"Unknown airport config '{airport_code}': {path} not found")
    with path.open("r", encoding="utf-8") as fh:
        return AirportConfig.from_dict(json.load(fh))


# ---------------------------------------------------------------------------
# Experiment #1: Wave-1 Slot Feasibility & Alternative-Slot Optimizer Schemas
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CommittedSlot:
    """An already-approved historic or locked slot pair in `Score`."""

    slot_id: str
    airline: str
    flight_no_arr: str
    flight_no_dep: str
    sector: str  # DOM | INT
    icao_code: str  # B | C | E | F
    pax_arr: int
    pax_dep: int
    arr_min: int
    dep_min: int
    is_historic: bool = True

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CommittedSlot":
        return cls(**data)


@dataclass(frozen=True)
class SlotRequest:
    """An incoming seasonal, ad-hoc airline, or General Aviation (GA) slot request."""

    request_id: str
    airline: str
    flight_no_arr: str
    flight_no_dep: str
    request_type: str  # SEASONAL_NEW | AD_HOC | GA_CHARTER
    sector: str  # DOM | INT
    icao_code: str  # B | C | E | F
    pax_arr: int
    pax_dep: int
    requested_arr_min: int
    requested_dep_min: int
    min_turn_min: int
    max_turn_min: int
    max_acceptable_shift_min: int = 45
    priority_weight: float = 1.0
    is_vip: bool = False

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SlotRequest":
        return cls(**data)


@dataclass(frozen=True)
class SlotScenario:
    """A deterministic peak-bank slot coordination replay scenario."""

    scenario_id: str
    airport_code: str
    split: str  # train | heldout | hero
    title: str
    description: str
    window_start_min: int
    window_end_min: int
    weather_capacity_factor: float
    committed_slots: Tuple[CommittedSlot, ...]
    incoming_requests: Tuple[SlotRequest, ...]

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SlotScenario":
        return cls(
            scenario_id=str(data["scenario_id"]),
            airport_code=str(data["airport_code"]),
            split=str(data["split"]),
            title=str(data["title"]),
            description=str(data["description"]),
            window_start_min=int(data["window_start_min"]),
            window_end_min=int(data["window_end_min"]),
            weather_capacity_factor=float(data.get("weather_capacity_factor", 1.0)),
            committed_slots=tuple(CommittedSlot.from_dict(c) for c in data["committed_slots"]),
            incoming_requests=tuple(SlotRequest.from_dict(r) for r in data["incoming_requests"]),
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SlotAlternative:
    """A workable alternative slot ranked for human Slot Coordinator review."""

    arr_min: int
    dep_min: int
    displacement_min: int
    label: str  # e.g., Closest Time | Zero Apron Contention | Peak-Smoothed
    reason: str

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SlotAlternative":
        return cls(**data)


@dataclass(frozen=True)
class SlotDecision:
    """Solver output for one incoming SlotRequest."""

    request_id: str
    status: str  # APPROVED | SHIFTED | REJECTED
    assigned_arr_min: Optional[int] = None
    assigned_dep_min: Optional[int] = None
    binding_constraints: Tuple[str, ...] = ()
    alternatives: Tuple[SlotAlternative, ...] = ()
    reason: str = ""

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SlotDecision":
        return cls(
            request_id=str(data["request_id"]),
            status=str(data["status"]),
            assigned_arr_min=data.get("assigned_arr_min"),
            assigned_dep_min=data.get("assigned_dep_min"),
            binding_constraints=tuple(str(b) for b in data.get("binding_constraints", [])),
            alternatives=tuple(SlotAlternative.from_dict(a) for a in data.get("alternatives", [])),
            reason=str(data.get("reason", "")),
        )


@dataclass(frozen=True)
class SlotPlan:
    """Complete candidate solution for a SlotScenario."""

    scenario_id: str
    policy_name: str
    decisions: Tuple[SlotDecision, ...]

    @property
    def decision_map(self) -> Dict[str, SlotDecision]:
        return {d.request_id: d for d in self.decisions}

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# Experiment #2: Close-Behind Stand & Gate Optimizer Schemas
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ShortConnectLink:
    """Connecting passenger group transferring from this flight to another departure."""

    target_flight_id: str
    pax_count: int
    min_connect_min: int

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ShortConnectLink":
        return cls(**data)


@dataclass(frozen=True)
class FlightTurnaround:
    """A single aircraft turnaround (arrival + departure rotation) on the apron."""

    flight_id: str
    arr_flight_no: str
    dep_flight_no: str
    airline: str
    sector: str  # DOM | INT
    icao_code: str  # B | C | E | F
    pax_arr: int
    pax_dep: int
    baseline_stand_id: str
    baseline_gate_id: str
    baseline_eibt_min: int
    baseline_eobt_min: int
    eibt_min: int
    eobt_min: int
    is_locked: bool = False
    is_vip: bool = False
    short_connects: Tuple[ShortConnectLink, ...] = ()

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FlightTurnaround":
        return cls(
            flight_id=str(data["flight_id"]),
            arr_flight_no=str(data["arr_flight_no"]),
            dep_flight_no=str(data["dep_flight_no"]),
            airline=str(data["airline"]),
            sector=str(data["sector"]),
            icao_code=str(data["icao_code"]),
            pax_arr=int(data["pax_arr"]),
            pax_dep=int(data["pax_dep"]),
            baseline_stand_id=str(data["baseline_stand_id"]),
            baseline_gate_id=str(data["baseline_gate_id"]),
            baseline_eibt_min=int(data["baseline_eibt_min"]),
            baseline_eobt_min=int(data["baseline_eobt_min"]),
            eibt_min=int(data["eibt_min"]),
            eobt_min=int(data["eobt_min"]),
            is_locked=bool(data.get("is_locked", False)),
            is_vip=bool(data.get("is_vip", False)),
            short_connects=tuple(ShortConnectLink.from_dict(sc) for sc in data.get("short_connects", [])),
        )


@dataclass(frozen=True)
class DisruptionEvent:
    """An upstream signal from First-Wave Flight Tracking, Slot Management, or WeatherNext."""

    event_id: str
    timestamp_min: int
    source_agent: str
    event_type: str  # ETA_SHIFT | TAIL_SWAP | STAND_AOG | AD_HOC_SLOT | SPECIAL_REQUEST
    target_id: str
    summary: str

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DisruptionEvent":
        return cls(**data)


@dataclass(frozen=True)
class StandScenario:
    """A deterministic Stand & Gate disruption or next-day planning replay scenario."""

    scenario_id: str
    airport_code: str
    split: str  # train | heldout | hero
    title: str
    description: str
    trigger_time_min: int
    weather_alert_active: bool
    blocked_stands: Dict[str, Tuple[Tuple[int, int], ...]]
    flights: Tuple[FlightTurnaround, ...]
    events: Tuple[DisruptionEvent, ...]
    linked_slot_scenario_id: Optional[str] = None

    @property
    def flight_map(self) -> Dict[str, FlightTurnaround]:
        return {f.flight_id: f for f in self.flights}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StandScenario":
        raw_blocked = data.get("blocked_stands", {})
        blocked: Dict[str, Tuple[Tuple[int, int], ...]] = {
            str(sid): tuple((int(w[0]), int(w[1])) for w in windows)
            for sid, windows in raw_blocked.items()
        }
        return cls(
            scenario_id=str(data["scenario_id"]),
            airport_code=str(data["airport_code"]),
            split=str(data["split"]),
            title=str(data["title"]),
            description=str(data["description"]),
            trigger_time_min=int(data["trigger_time_min"]),
            weather_alert_active=bool(data.get("weather_alert_active", False)),
            blocked_stands=blocked,
            flights=tuple(FlightTurnaround.from_dict(f) for f in data["flights"]),
            events=tuple(DisruptionEvent.from_dict(e) for e in data.get("events", [])),
            linked_slot_scenario_id=data.get("linked_slot_scenario_id"),
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class StandAssignment:
    """Solver output assigning one flight turnaround to a stand (with optional split-stay tow)."""

    flight_id: str
    stand_id: str
    gate_id: str
    requires_tow: bool = False
    tow_to_stand_id: Optional[str] = None
    tow_start_min: Optional[int] = None
    reason: str = ""

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StandAssignment":
        return cls(**data)


@dataclass(frozen=True)
class StandPlan:
    """Complete candidate Gantt assignment for a StandScenario."""

    scenario_id: str
    policy_name: str
    assignments: Tuple[StandAssignment, ...]

    @property
    def assignment_map(self) -> Dict[str, StandAssignment]:
        return {a.flight_id: a for a in self.assignments}

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# Shared Deterministic Hard-Safety Validation Result Schema
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Violation:
    gate: str
    entity_id: str
    message: str


@dataclass(frozen=True)
class ValidationResult:
    is_valid: bool
    hard_violation_count: int
    violations: Tuple[Violation, ...] = ()
    gate_summary: Dict[str, bool] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
