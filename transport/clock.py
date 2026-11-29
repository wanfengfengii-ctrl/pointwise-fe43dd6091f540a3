from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction


@dataclass(frozen=True)
class ClockState:
    walk: Fraction
    anchor_walk: Fraction
    anchor_media: Fraction
    rate: int


@dataclass(frozen=True)
class RateCut:
    request_id: str
    walk: Fraction
    media: Fraction
    rate: int

    def as_dict(self):
        return {'request_id': self.request_id, 'walk': encode_tick(self.walk),
                'media': encode_tick(self.media), 'rate': self.rate}

    @classmethod
    def from_dict(cls, value):
        request_id = value['request_id']
        walk, media = decode_tick(value['walk']), decode_tick(value['media'])
        if not isinstance(request_id, str) or not request_id or walk < 0 or media < 0:
            raise ValueError('invalid rate receipt')
        return cls(request_id, walk, media, validate_rate(value['rate']))


def validate_rate(value):
    if type(value) is not int or value not in (1, 2):
        raise ValueError('rate must be 1 or 2')
    return value


def decode_tick(value):
    if type(value) is not int and not isinstance(value, (str, Decimal, Fraction)):
        raise ValueError('walk must be an integer, decimal or rational number')
    try:
        return Fraction(value)
    except (ValueError, ZeroDivisionError, OverflowError) as error:
        raise ValueError('invalid walk time') from error


def encode_tick(value):
    return value.numerator if value.denominator == 1 else str(value)


def media_at(clock, walk):
    return clock.anchor_media + clock.rate * (walk - clock.anchor_walk)


def time_at_media(clock, media):
    return clock.anchor_walk + (media - clock.anchor_media) / clock.rate


def reanchor(clock, rate):
    return ClockState(clock.walk, clock.walk, media_at(clock, clock.walk), validate_rate(rate))
