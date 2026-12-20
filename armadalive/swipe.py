"""Which word a finger meant that slid over the letters in one go.

The path is compared with the ideal path of every word that starts and ends near where the finger did, and what is close and common wins. This
is the idea of SHARK2 (Kristensson and Zhai, 2004) in plain Python: it runs once, when the finger lifts. The words are in words_en.txt, see CREDITS.md."""
from bisect import bisect_left
from collections import defaultdict
from math import hypot
import os

WORDS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "words_en.txt")     # every line: how common, then the words
POINTS, COARSE = 32, 4      # points a path is compared at; the first look takes every fourth
REACH = 1.3                 # keys between an end of the path and the letter there
FINALISTS = 60              # words that get the full comparison
RARE = 0.004                # cost of one step less common, against square keys of distance
ENDS = 5                    # how much more the first and the last point count: there the finger was put down and lifted with care
Y = 1.15                    # a row counts a little more than a column: the keys are higher than wide


def resample(points, count=POINTS):
    """The same path as `count` points at equal distances along it."""
    along = [0.0]
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        along.append(along[-1] + hypot(bx - ax, by - ay))
    total, out, i = along[-1], [], 1
    if not total:
        return [points[0]] * count
    for n in range(count):
        at = total * n / (count - 1)
        while i < len(along) - 1 and along[i] < at:
            i += 1
        (ax, ay), (bx, by) = points[i - 1], points[i]
        part = (at - along[i - 1]) / ((along[i] - along[i - 1]) or 1)
        out.append((ax + (bx - ax) * part, ay + (by - ay) * part))
    return out


def length(points):
    return sum(hypot(bx - ax, by - ay) for (ax, ay), (bx, by) in zip(points, points[1:]))


def _apart(a, b):
    """Mean square distance of two paths, where each point may look a little ahead or back: nobody slides at an even pace around corners."""
    total, last = 0.0, len(a) - 1
    for i, (x, y) in enumerate(a):
        total += min([(x - u) ** 2 + (y - v) ** 2 for u, v in b[max(0, i - 2):i + 3]]) if 0 < i < last else ENDS * ((x - b[i][0]) ** 2 + (y - b[i][1]) ** 2)
    return total / len(a)


class Decoder:
    """`centres`: letter -> the middle of its key, in keys (1.0 is from one key to the next)."""

    def __init__(self, centres, path=WORDS):
        self._centres = {letter: (x, y * Y) for letter, (x, y) in centres.items()}
        self._groups = defaultdict(list)        # (first, last letter) -> (length of the path, how common, word)
        with open(path, encoding="ascii") as file:
            for line in file:
                common, *words = line.split()
                for word in words:
                    ideal = self._ideal(word)
                    self._groups[word[0].lower(), word[-1].lower()].append((length(ideal), int(common), word))
        for group in self._groups.values():
            group.sort()

    def _ideal(self, word):
        return [self._centres[letter] for letter in word.lower() if letter != "'"]

    def _near(self, point):
        return [letter for letter, (x, y) in self._centres.items() if hypot(point[0] - x, point[1] - y) < REACH]

    def words(self, points, count=4):
        """The words that fit best, best first."""
        points = [(x, y * Y) for x, y in points]
        if len(points) < 2:
            return []
        drawn, long = resample(points), length(points)
        coarse, found = drawn[::COARSE] + drawn[-1:], []
        for first in self._near(points[0]):
            for last in self._near(points[-1]):
                group = self._groups.get((first, last), ())
                # corners are cut and overshot, so the length only has to be similar
                for ideal_long, common, word in group[bisect_left(group, (long * 0.7 - 1.2,)):bisect_left(group, (long * 1.3 + 1.5,))]:
                    ideal = resample(self._ideal(word), len(coarse))
                    rough = sum((x - u) ** 2 + (y - v) ** 2 for (x, y), (u, v) in zip(coarse, ideal)) / len(coarse)
                    found.append((rough - common * RARE, common, word))
        found.sort()
        scored = sorted((_apart(drawn, resample(self._ideal(word))) - common * RARE, word) for _, common, word in found[:FINALISTS])
        return [word for _, word in scored[:count]]
