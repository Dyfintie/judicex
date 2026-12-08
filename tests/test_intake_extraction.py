import sys
import unittest
from datetime import date, datetime
from pathlib import Path

from judicex_memory_os.intake_extraction import (
    LAND_FIELDS, parse_date, resolve_relative_date, suggestions, words_to_number,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import score_intake_extraction  # noqa: E402


def form(*lines):
    return suggestions([{"text": line} for line in lines])


def values(field):
    return [(c["value"], c["turns"]) for c in field["candidates"]]


class DemoScriptTests(unittest.TestCase):
    def test_script_fills_all_five_fields_with_sources(self):
        result = form(
            "My name is Asha Rao.",
            "I sent the invoice to Northstar Studio on 12 November 2026 for 18,000 rupees.",
            "Payment was due on 30 November 2026.",
        )
        expected = {
            "client": ("Asha Rao", 1),
            "other_party": ("Northstar Studio", 2),
            "amount": ("18,000 rupees", 2),
            "sent_date": ("12 November 2026", 2),
            "due_date": ("30 November 2026", 3),
        }
        for key, (value, turn) in expected.items():
            field = result[key]
            self.assertEqual(field["status"], "suggested", key)
            self.assertEqual(field["value"], value)
            self.assertEqual(field["candidates"][0]["turn"], turn)
            self.assertEqual(field["question"], "")
        self.assertIn("Northstar Studio", result["other_party"]["candidates"][0]["quote"])

    def test_due_date_missing_after_two_statements(self):
        result = form(
            "My name is Asha Rao.",
            "I sent the invoice to Northstar Studio on 12 November 2026 for 18,000 rupees.",
        )
        self.assertEqual(result["due_date"]["status"], "missing")
        self.assertEqual(result["due_date"]["value"], "")
        self.assertEqual(result["due_date"]["question"], "What was the payment due date?")


class FarmParcelTests(unittest.TestCase):
    def test_parcel_subdivisions_keep_their_full_identifiers_and_sources(self):
        turns = [{"text": f"The paper says Gat number {parcel}."}
                 for parcel in ("42/1/A", "42/1/B", "42-2", "42/1/A")]
        field = suggestions(turns, fields=LAND_FIELDS)["parcel"]
        self.assertEqual(field["status"], "conflicting")
        self.assertEqual(values(field), [("42/1/A", [1, 4]), ("42/1/B", [2]), ("42-2", [3])])

    def test_incomplete_parcel_does_not_suggest_a_shorter_number(self):
        field = suggestions([{"text": "The paper says Gat number 42/."}], fields=LAND_FIELDS)["parcel"]
        self.assertEqual(field["status"], "missing")


class ConflictTests(unittest.TestCase):
    def test_same_date_two_spellings_is_one_candidate(self):
        result = form(
            "Payment was due on 30 November 2026.",
            "Payment was due on November 30th, 2026.",
            "It was due by 30/11/2026.",
        )
        self.assertEqual(result["due_date"]["status"], "suggested")
        self.assertEqual(values(result["due_date"]), [("30 November 2026", [1, 2, 3])])

    def test_different_dates_conflict(self):
        result = form("Payment was due on 30 November 2026.", "Payment was due on 5 December 2026.")
        field = result["due_date"]
        self.assertEqual(field["status"], "conflicting")
        self.assertEqual(field["value"], "")
        self.assertEqual([c["turn"] for c in field["candidates"]], [1, 2])
        self.assertTrue(field["question"])

    def test_same_amount_in_different_formats_is_one_candidate(self):
        result = form(
            "I sent the invoice for 18,000 rupees.",
            "The total on it was INR 18,000.",
            "It says Rs. 18000 at the bottom.",
            "₹18,000.00 in total.",
        )
        self.assertEqual(result["amount"]["status"], "suggested")
        self.assertEqual(result["amount"]["candidates"][0]["turns"], [1, 2, 3, 4])

    def test_lakh_and_crore_amounts(self):
        result = form(
            "The invoice was for 1.5 lakh rupees.",
            "It says Rs 1,50,000 on it.",
            "So 1.5 lakh in total.",
            "That is ₹1.5 lakhs.",
        )
        self.assertEqual(result["amount"]["status"], "suggested")
        self.assertEqual(result["amount"]["candidates"][0]["turns"], [1, 2, 3, 4])
        self.assertEqual(form("The contract was worth INR 2 crore.")["amount"]["value"], "INR 2 crore")
        self.assertEqual(form("The invoice was for 2 lakh and 20,000 rupees.")["amount"]["status"], "conflicting")

    def test_lakh_payment_is_a_hint(self):
        field = form("They paid 1 lakh last week.")["amount"]
        self.assertEqual(field["status"], "missing")
        self.assertEqual(len(field["hints"]), 1)

    def test_lakh_does_not_match_inside_words(self):
        self.assertEqual(form("I had 2 lakhsmi idols.")["amount"]["status"], "missing")

    def test_different_amounts_conflict(self):
        result = form("The invoice was for 18,000 rupees.", "Actually the invoice was INR 20,000.")
        self.assertEqual(result["amount"]["status"], "conflicting")

    def test_name_case_does_not_create_a_conflict(self):
        result = form("My name is Asha Rao.", "my name is asha rao")
        self.assertEqual(result["client"]["status"], "suggested")


class PartialPaymentTests(unittest.TestCase):
    def test_partial_payment_alone_leaves_amount_blank(self):
        for line in (
            "They paid 5,000 rupees last week.",
            "I received INR 5,000 from them.",
            "They still owe me 13,000 rupees.",
            "The balance of Rs 13,000 is unpaid.",
            "5,000 rupees was paid in advance.",
            "INR 13,000 is still pending.",
        ):
            with self.subTest(line=line):
                field = form(line)["amount"]
                self.assertEqual(field["status"], "missing")
                self.assertEqual(field["value"], "")
                self.assertEqual(len(field["hints"]), 1)
                self.assertEqual(field["hints"][0]["turn"], 1)

    def test_total_survives_a_partial_payment_in_the_same_statement(self):
        field = form("The invoice was for 18,000 rupees and they paid 5,000 rupees.")["amount"]
        self.assertEqual(field["status"], "suggested")
        self.assertEqual(field["value"], "18,000 rupees")
        self.assertEqual(len(field["hints"]), 1)

    def test_no_payment_statement_keeps_the_total(self):
        field = form("I received no payment for my invoice of 18,000 rupees.")["amount"]
        self.assertEqual(field["value"], "18,000 rupees")


class MissingDateTests(unittest.TestCase):
    def test_date_without_year_is_a_hint_not_a_value(self):
        field = form("Payment was due on 30 November.")["due_date"]
        self.assertEqual(field["status"], "missing")
        self.assertIn("not a full date", field["hints"][0]["text"])
        self.assertTrue(field["question"])

    def test_relative_dates_are_hints(self):
        for line in ("I sent the invoice last week.", "It was due by the end of November."):
            with self.subTest(line=line):
                result = form(line)
                key = "sent_date" if "sent" in line else "due_date"
                self.assertEqual(result[key]["status"], "missing")
                self.assertEqual(len(result[key]["hints"]), 1)

    def test_impossible_date_is_a_hint(self):
        field = form("Payment was due on 31 November 2026.")["due_date"]
        self.assertEqual(field["status"], "missing")
        self.assertIn("not a real calendar date", field["hints"][0]["text"])

    def test_ambiguous_numeric_date_asks_for_confirmation(self):
        field = form("Payment was due on 05/12/2026.")["due_date"]
        self.assertEqual(field["status"], "missing")
        self.assertIn("ambiguous format", field["hints"][0]["text"])

    def test_partial_then_full_date_resolves(self):
        field = form("It was due on 30 November.", "Sorry, 30 November 2026, payment was due on 30 November 2026.")["due_date"]
        self.assertEqual(field["status"], "suggested")
        self.assertEqual(field["value"], "30 November 2026")

    def test_parse_date_formats(self):
        for text in ("2026-11-30", "30/11/2026", "30-11-2026", "30 Nov 2026", "30th of November, 2026",
                     "Nov 30, 2026", "November 30th 2026"):
            with self.subTest(text=text):
                self.assertEqual(parse_date(text), "2026-11-30")
        self.assertEqual(parse_date("15 Sept 2026"), "2026-09-15")
        self.assertIsNone(parse_date("31/11/2026"))


class FalsePositiveTests(unittest.TestCase):
    def test_i_am_phrases_are_not_names(self):
        result = form("I am still waiting for the money.", "I'm a freelance designer.", "I'm Not sure.")
        self.assertEqual(result["client"]["status"], "missing")

    def test_i_am_with_a_name(self):
        self.assertEqual(form("Hi, I'm Asha Rao.")["client"]["value"], "Asha Rao")

    def test_reminder_date_is_not_the_sent_date(self):
        result = form("I sent a reminder on 1 December 2026.", "I sent them a follow-up email on 3 December 2026.")
        self.assertEqual(result["sent_date"]["status"], "missing")

    def test_issue_or_unrelated_email_date_is_not_the_sent_date(self):
        result = form("I issued the invoice on 1 December 2026.", "I sent you an email on 3 December 2026.")
        self.assertEqual(result["sent_date"]["status"], "missing")
        result = form("I sent it on 12 November 2026.")
        self.assertEqual(result["sent_date"]["value"], "12 November 2026")

    def test_due_date_in_a_sent_statement_is_not_the_sent_date(self):
        result = form("I sent the invoice for 18,000 rupees and it was due on 30 November 2026.")
        self.assertEqual(result["sent_date"]["status"], "missing")
        self.assertEqual(result["due_date"]["value"], "30 November 2026")

    def test_other_party_stops_before_trailing_words(self):
        result = form("I sent the invoice to Northstar Studio by email on 12 November 2026.")
        self.assertEqual(result["other_party"]["value"], "Northstar Studio")
        self.assertEqual(result["sent_date"]["value"], "12 November 2026")

    def test_other_party_keeps_company_suffix(self):
        result = form(
            "I sent the invoice to Northstar Studio Pvt. Ltd. on 12 November 2026.",
            "I invoiced Northstar Studio Pvt. Ltd.",
        )
        self.assertEqual(result["other_party"]["status"], "suggested")
        self.assertEqual(result["other_party"]["value"], "Northstar Studio Pvt. Ltd")
        self.assertEqual(result["sent_date"]["value"], "12 November 2026")
        self.assertEqual(form("I invoiced Acme Ltd. They never paid.")["other_party"]["value"], "Acme Ltd")
        self.assertEqual(form("I invoiced Rao & Sons, Inc. last month.")["other_party"]["value"], "Rao & Sons")


class FarmPhrasingTests(unittest.TestCase):
    def land(self, *lines):
        return suggestions([{"text": line} for line in lines], fields=LAND_FIELDS)

    def test_village_before_the_word_village(self):
        for line in ("I am from Shirur village.", "My field is in Shirur village.", "The village is Shirur."):
            with self.subTest(line=line):
                self.assertEqual(self.land(line)["village"]["value"], "Shirur")
        self.assertEqual(self.land("I walked to the village yesterday.")["village"]["status"], "missing")

    def test_other_ways_to_say_the_fence_moved(self):
        for line in (
            "The neighbour shifted the fence by two metres.",
            "My neighbor pushed his boundary into my field.",
            "My neighbour has moved the fence two feet.",
        ):
            with self.subTest(line=line):
                self.assertEqual(self.land(line)["issue"]["status"], "suggested")

    def test_other_ways_to_say_first_noticed(self):
        for line in (
            "I first saw it on 3 October 2026.",
            "I noticed the new fence on 3 October 2026.",
            "I spotted the change on 3 October 2026.",
        ):
            with self.subTest(line=line):
                self.assertEqual(self.land(line)["observed_date"]["value"], "3 October 2026")
        self.assertEqual(self.land("I saw the lawyer on 3 October 2026.")["observed_date"]["status"], "missing")


class CaseSheetTests(unittest.TestCase):
    def test_every_sample_statement_gets_the_expected_value(self):
        for case in score_intake_extraction.load_cases():
            with self.subTest(profile=case["profile"], field=case["field"], text=case["text"]):
                passed, got = score_intake_extraction.run_case(case)
                self.assertTrue(passed, f"expected {case['expect']!r}, got {got!r}")


class SpokenNumberTests(unittest.TestCase):
    def test_words_to_number(self):
        for text, expected in (
            ("eighteen thousand", 18000), ("twenty-five thousand five hundred", 25500),
            ("two lakh", 200000), ("one lakh twenty five thousand", 125000),
            ("two crore fifty lakhs", 25000000), ("a thousand", 1000), ("nine hundred and ninety", 990),
        ):
            with self.subTest(text=text):
                self.assertEqual(words_to_number(text), expected)
        self.assertIsNone(words_to_number("rupees"))

    def test_words_and_digits_are_one_amount(self):
        result = form(
            "The invoice was for eighteen thousand rupees.",
            "It says 18,000 rupees.",
            "That is 18 thousand rupees.",
        )
        self.assertEqual(result["amount"]["status"], "suggested")
        self.assertEqual(result["amount"]["candidates"][0]["turns"], [1, 2, 3])

    def test_devanagari_lakh_matches_digits(self):
        result = form("बिल २ लाख रुपये का था.", "The invoice was for 2,00,000 rupees.")
        self.assertEqual(result["amount"]["status"], "suggested")

    def test_indic_and_english_month_are_one_date(self):
        result = form("Payment was due on 30 नोव्हेंबर 2026.", "Payment was due on 30 November 2026.")
        self.assertEqual(result["due_date"]["status"], "suggested")
        self.assertEqual(parse_date("३० नवंबर २०२६"), "2026-11-30")


class LandMeasureTests(unittest.TestCase):
    def land(self, *lines):
        return suggestions([{"text": line} for line in lines], fields=LAND_FIELDS)

    def test_same_area_in_words_and_digits(self):
        self.assertEqual(self.land("My field is 2 acres.", "I have two acre.")["area"]["status"], "suggested")

    def test_different_areas_conflict(self):
        self.assertEqual(self.land("My field is 2 acres.", "My field is 20 guntha.")["area"]["status"], "conflicting")

    def test_distance_needs_a_moved_boundary(self):
        field = self.land("The neighbour shifted the fence by 2 metres.", "The road is 200 metres away.")["distance"]
        self.assertEqual(field["status"], "suggested")
        self.assertEqual(field["value"], "2 metres")


class RelativeDateTests(unittest.TestCase):
    # Tuesday 8 December 2026.
    TODAY = date(2026, 12, 8)

    def test_resolve_relative_date(self):
        for phrase, expected in (
            ("yesterday", date(2026, 12, 7)), ("today", self.TODAY), ("tomorrow", date(2026, 12, 9)),
            ("last Monday", date(2026, 12, 7)), ("last Tuesday", date(2026, 12, 1)),
            ("next Tuesday", date(2026, 12, 15)), ("next Friday", date(2026, 12, 11)),
            ("a week ago", date(2026, 12, 1)),
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(resolve_relative_date(phrase, self.TODAY), expected)
        for phrase in ("this Friday", "last week", "next month", "a few days ago", "early November"):
            with self.subTest(phrase=phrase):
                self.assertIsNone(resolve_relative_date(phrase, self.TODAY))

    def test_hint_offers_the_date_to_confirm_but_does_not_fill_the_field(self):
        said_at = datetime(2026, 12, 8, 11, 0).timestamp()
        field = suggestions([{"text": "Payment was due last Monday.", "received_at": said_at}])["due_date"]
        self.assertEqual(field["status"], "missing")
        self.assertEqual(field["value"], "")
        hint = field["hints"][0]["text"]
        self.assertIn("not a full date", hint)
        self.assertIn("If it was said on 8 December 2026, it means 7 December 2026.", hint)
        self.assertIn("Confirm", hint)

    def test_vague_phrase_gets_no_date(self):
        field = suggestions([{"text": "I sent the invoice last week."}])["sent_date"]
        self.assertNotIn("it means", field["hints"][0]["text"])


if __name__ == "__main__":
    unittest.main()
