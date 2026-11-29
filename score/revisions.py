from dataclasses import dataclass

from score.cues import Cue
from score.revision_store import RevisionStore
from score.validation import validate_score


@dataclass(frozen=True)
class ProofedScore:
    revision_id: int
    cues: tuple[Cue, ...]


def freeze_revision(store: RevisionStore, entries):
    cues = validate_score(entries)
    return ProofedScore(store.insert(cues), cues)


def load_revision(store: RevisionStore, revision_id):
    cues = store.get(revision_id)
    if cues is None:
        return None
    return ProofedScore(revision_id, cues)
