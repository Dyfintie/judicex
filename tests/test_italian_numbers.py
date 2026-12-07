import unittest

from judicex_memory_os.italian_numbers import parse, to_words
from judicex_memory_os.atomizer import compile_document_atoms


class ItalianCardinalTests(unittest.TestCase):

    def test_round_trip(self):
        for value in range(1000):
            with self.subTest(value=value):
                self.assertEqual(parse(to_words(value)), value)

    def test_larger_numbers(self):
        for value in (1182, 2889, 182000, 182189, 999989):
            with self.subTest(value=value):
                self.assertEqual(parse(to_words(value)), value)

    def test_spellings(self):
        self.assertEqual(parse("centottantadue"), 182)
        self.assertEqual(parse("centoottantadue"), 182)
        self.assertIsNone(parse("centottantabar"))

    def test_deadline_extraction(self):
        atoms = compile_document_atoms({
            "id": "example:deadline",
            "title": "Synthetic deadline example",
            "content": "Il pagamento avviene entro centottantadue giorni.",
        })

        self.assertTrue(any(
            atom.atom_type == "deadline"
            and atom.value == "182"
            and atom.unit == "giorni"
            for atom in atoms
        ))


if __name__ == "__main__":
    unittest.main()
