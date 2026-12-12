import unittest

from units import c_to_f, f_to_c, km_to_miles


class TestUnits(unittest.TestCase):
    def test_c_to_f(self):
        self.assertAlmostEqual(c_to_f(0), 32)
        self.assertAlmostEqual(c_to_f(100), 212)
        self.assertAlmostEqual(c_to_f(-40), -40)

    def test_f_to_c(self):
        self.assertAlmostEqual(f_to_c(32), 0)
        self.assertAlmostEqual(f_to_c(212), 100)
        self.assertAlmostEqual(f_to_c(-459.67), -273.15)

    def test_f_to_c_below_absolute_zero(self):
        with self.assertRaises(ValueError) as ctx:
            f_to_c(-459.68)
        self.assertTrue(str(ctx.exception).startswith("invalid:"))

    def test_km_to_miles(self):
        self.assertAlmostEqual(km_to_miles(0), 0)
        self.assertAlmostEqual(km_to_miles(1.609344), 1)
        self.assertAlmostEqual(km_to_miles(10), 6.213711922373339)

    def test_km_to_miles_negative(self):
        with self.assertRaises(ValueError) as ctx:
            km_to_miles(-1)
        self.assertTrue(str(ctx.exception).startswith("invalid:"))


if __name__ == "__main__":
    unittest.main()
