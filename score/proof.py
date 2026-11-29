from dataclasses import dataclass

from score.cues import Cue
from score.revisions import ProofedScore


@dataclass(frozen=True)
class ProofBoundary:
    beat: int
    kind: str
    cue_id: str

    def as_dict(self):
        return {'beat': self.beat, 'kind': self.kind, 'cue_id': self.cue_id}


def build_proof(cues: tuple[Cue, ...]):
    boundaries = []
    for cue in cues:
        boundaries.append(ProofBoundary(cue.start, 'start', cue.cue_id))
        boundaries.append(ProofBoundary(cue.end, 'end', cue.cue_id))
    return sorted(boundaries, key=lambda edge: (edge.beat, edge.kind == 'start', edge.cue_id))


def proof(score: ProofedScore):
    return {
        'revision_id': score.revision_id,
        'cues': [cue.as_dict() for cue in score.cues],
        'boundaries': [edge.as_dict() for edge in build_proof(score.cues)],
    }
