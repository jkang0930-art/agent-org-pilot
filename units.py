KM_PER_MILE = 1.609344
ABSOLUTE_ZERO_F = -459.67


def c_to_f(c):
    return c * 9 / 5 + 32


def f_to_c(f):
    if f < ABSOLUTE_ZERO_F:
        raise ValueError(f"invalid: {f} F is below absolute zero")
    return (f - 32) * 5 / 9


def km_to_miles(km):
    if km < 0:
        raise ValueError(f"invalid: {km} km is a negative distance")
    return km / KM_PER_MILE
