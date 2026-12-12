import statistics


def mean(values):
    try:
        return statistics.mean(values)
    except statistics.StatisticsError:
        raise ValueError("invalid: empty sequence") from None


def median(values):
    try:
        return statistics.median(values)
    except statistics.StatisticsError:
        raise ValueError("invalid: empty sequence") from None
