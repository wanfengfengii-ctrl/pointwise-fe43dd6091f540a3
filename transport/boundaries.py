from dataclasses import dataclass, replace
from fractions import Fraction

from score.cues import Cue
from transport.clock import ClockState, time_at_media


@dataclass(frozen=True)
class PlannedBoundary:
    cue_id: str
    text: str
    kind: str
    beat: int
    walk: Fraction

    def at_clock(self, clock):
        return replace(self, walk=time_at_media(clock, self.beat))


def build_plan(cues: tuple[Cue, ...], clock: ClockState):
    edges = []
    for cue in cues:
        edges.append(PlannedBoundary(cue.cue_id, cue.text, 'start', cue.start,
                                     time_at_media(clock, cue.start)))
        edges.append(PlannedBoundary(cue.cue_id, cue.text, 'end', cue.end,
                                     time_at_media(clock, cue.end)))
    return tuple(sorted(edges, key=lambda edge: (edge.beat, edge.kind == 'start', edge.cue_id)))


def due_boundaries(plan, through):
    due = []
    for edge in plan:
        if edge.walk > through:
            break
        due.append(edge)
    return due
