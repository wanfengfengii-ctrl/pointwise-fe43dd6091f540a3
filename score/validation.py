from score.cues import Cue


class ScoreValidationError(ValueError):
    pass


def validate_score(entries):
    if not isinstance(entries, list):
        raise ScoreValidationError('cues must be a list')
    seen = set()
    cues = []
    for position, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            raise ScoreValidationError(f'cue {position} must be an object')
        cue_id = entry.get('cue_id')
        text = entry.get('text')
        start, end = entry.get('start'), entry.get('end')
        if (not isinstance(cue_id, str) or not cue_id.strip()
                or any(ord(character) < 32 for character in cue_id)):
            raise ScoreValidationError(f'cue {position} must have a cue_id')
        if cue_id in seen:
            raise ScoreValidationError(f'duplicate cue_id {cue_id}')
        if not isinstance(text, str) or not text.strip():
            raise ScoreValidationError(f'cue {cue_id} must have text')
        if type(start) is not int or type(end) is not int or start < 0 or end <= start:
            raise ScoreValidationError(f'cue {cue_id} must have integer beats with 0 <= start < end')
        seen.add(cue_id)
        cues.append(Cue(cue_id, text, start, end))
    return tuple(cues)
