import random, unittest

from armadalive import keyboard as kb, keyboard_layout as layout, swipe


def centres():
    return {k["value"]: ((k["x"] + k["w"] / 2) / layout.PITCH[0], (k["y"] + k["h"] / 2) / layout.PITCH[1]) for k in layout.build() if k["letter"]}


def draw(word, noise=0.0, seed=1):
    """A finger that goes over the letters of a word, more or less exactly."""
    chance, out = random.Random(seed), []
    via = [(x + chance.gauss(0, noise), y + chance.gauss(0, noise)) for x, y in (centres()[c] for c in word.lower() if c != "'")]
    for (ax, ay), (bx, by) in zip(via, via[1:]):
        out += [(ax + (bx - ax) * i / 8, ay + (by - ay) * i / 8) for i in range(9)]
    return out


class Swipe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.decoder = swipe.Decoder(centres())

    def test_every_word_can_be_typed(self):
        with open(swipe.WORDS) as file:
            words = [word for line in file for word in line.split()[1:]]
        self.assertGreater(len(words), 40000)
        self.assertLessEqual({c for word in words for c in word}, set(layout.US_MAP))

    def test_clean_swipes(self):
        for word in ("hello", "keyboard", "this", "people", "screen", "Nintendo", "don't"):
            self.assertEqual(self.decoder.words(draw(word))[0], word)

    def test_sloppy_swipes_are_at_least_among_the_choices(self):
        words = ("hello", "keyboard", "because", "would", "people", "screen", "question", "through", "water", "problem")
        found = [word in self.decoder.words(draw(word, 0.25, seed)) for word in words for seed in range(5)]
        self.assertGreater(sum(found) / len(found), 0.9)

    def test_no_path_no_word(self):
        self.assertEqual(self.decoder.words([]), [])
        self.assertEqual(self.decoder.words([(3, 3)]), [])
        self.assertEqual(self.decoder.words([(50, 50), (60, 60)]), [])
        self.decoder.words([(3, 3), (3, 3)])


if __name__ == "__main__":
    unittest.main()
