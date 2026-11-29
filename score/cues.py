from dataclasses import dataclass


@dataclass(frozen=True)
class Cue:
    cue_id: str
    text: str
    start: int
    end: int

    def as_dict(self):
        return {'cue_id': self.cue_id, 'text': self.text, 'start': self.start, 'end': self.end}
