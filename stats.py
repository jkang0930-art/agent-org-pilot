# statistics.StatisticsError subclasses ValueError, so empty input raises ValueError.
from statistics import mean, median

__all__ = ["mean", "median"]
