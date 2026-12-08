"""Rules-based field extraction for the unpaid-invoice intake demo.

Each client statement is scanned for the five intake fields. Every candidate
keeps the statement numbers it came from and a short quote, so the lawyer can
check it. Distinct candidates are never merged into one value: two different
answers stay visible as a conflict until the lawyer resolves them.

Statuses per field:
    missing      no usable candidate, the follow-up question is shown
    suggested    exactly one distinct candidate fills the draft input
    conflicting  two or more distinct candidates, the input stays empty

Hints explain why a statement was not used, for example a date without a
year or an amount that is a partial payment rather than the invoice total.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation


MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
# Hindi and Marathi month names, as clients mix them into English answers.
# Nukta letters are listed both precomposed and as letter + nukta.
INDIC_MONTHS = {
    "जनवरी": 1, "जानेवारी": 1,
    "फरवरी": 2, "फ़रवरी": 2, "फ़रवरी": 2, "फेब्रुवारी": 2,
    "मार्च": 3,
    "अप्रैल": 4, "एप्रिल": 4,
    "मई": 5, "मे": 5,
    "जून": 6,
    "जुलाई": 7, "जुलै": 7,
    "अगस्त": 8, "ऑगस्ट": 8,
    "सितंबर": 9, "सितम्बर": 9, "सप्टेंबर": 9,
    "अक्टूबर": 10, "अक्तूबर": 10, "ऑक्टोबर": 10,
    "नवंबर": 11, "नवम्बर": 11, "नोव्हेंबर": 11,
    "दिसंबर": 12, "दिसम्बर": 12, "डिसेंबर": 12,
}
# Devanagari has combining vowel signs that are not \w, so \b cannot mark a word end.
INDIC_END = r"(?![ऀ-ॿ])"
INDIC_MONTH = "(?:" + "|".join(sorted(INDIC_MONTHS, key=len, reverse=True)) + ")" + INDIC_END
MONTH = (
    r"(?:(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    rf"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?|{INDIC_MONTH})"
)
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
DAY = r"\d{1,2}(?:st|nd|rd|th)?"
YEAR = r"\d{4}"

# Full dates need a day, month and year. Numeric dates are read day first,
# when the day makes the order clear (30/11/2026 is 30 November 2026).
FULL_DATE = (
    rf"(?:\d{{4}}-\d{{1,2}}-\d{{1,2}}"
    rf"|\d{{1,2}}[/.-]\d{{1,2}}[/.-]\d{{4}}"
    rf"|{DAY}\s+(?:of\s+)?{MONTH},?\s+{YEAR}"
    rf"|{MONTH}\s+{DAY},?\s+{YEAR})"
)
# Mentions that point at a date but cannot fill the field on their own.
PARTIAL_DATE = (
    rf"(?:{DAY}\s+(?:of\s+)?{MONTH}(?!,?\s+\d)"
    rf"|{MONTH}\s+{DAY}\b(?!,?\s+\d)"
    rf"|(?:early|mid|late|end\s+of|the\s+end\s+of)\s+{MONTH}"
    rf"|(?:last|next|this)\s+(?:week|month|monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
    rf"|yesterday|today|tomorrow|a\s+(?:few\s+days|week|month)\s+ago)"
)
ANY_DATE = rf"(?P<date>{FULL_DATE}|{PARTIAL_DATE})(?![\w/])"

CURRENCY_CODES = {
    "inr": "INR", "rs": "INR", "rs.": "INR", "₹": "INR", "rupee": "INR", "rupees": "INR",
    "rupaye": "INR", "rupaiye": "INR", "रुपये": "INR", "रुपए": "INR", "रुपया": "INR",
    "रुपयांचे": "INR", "रु": "INR", "रु.": "INR",
    "usd": "USD", "$": "USD", "dollar": "USD", "dollars": "USD",
    "eur": "EUR", "€": "EUR", "euro": "EUR", "euros": "EUR",
    "gbp": "GBP", "£": "GBP", "pound": "GBP", "pounds": "GBP",
}
NUMBER = r"\d[\d,]*(?:\.\d{1,2})?"

# Number words, as speech-to-text often writes "eighteen thousand" instead of 18,000.
SMALL_NUMBERS = {
    word: value for value, word in enumerate((
        "zero one two three four five six seven eight nine ten eleven twelve thirteen "
        "fourteen fifteen sixteen seventeen eighteen nineteen"
    ).split())
}
SMALL_NUMBERS.update({word: 10 * value for value, word in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)})
LARGE_NUMBERS = {"thousand": 1_000, "lakh": 100_000, "lac": 100_000, "million": 1_000_000, "crore": 10_000_000}
NUMBER_WORD = (
    r"\b(?:" + "|".join(sorted(SMALL_NUMBERS, key=len, reverse=True))
    + r"|hundred|thousand|lakhs?|lacs?|million|crores?)\b"
)
NUMBER_WORDS = rf"(?:\ba\s+)?{NUMBER_WORD}(?:(?:\s+and\s+|[\s-]+){NUMBER_WORD})*"


def words_to_number(text):
    """'twenty-five thousand five hundred' -> 25500. Returns None for no number words."""
    total = current = 0
    seen = False
    for word in re.findall(r"[a-z]+", text.casefold()):
        word = word[:-1] if word in {"lakhs", "lacs", "crores"} else word
        if word in SMALL_NUMBERS:
            current += SMALL_NUMBERS[word]
        elif word == "hundred":
            current = (current or 1) * 100
        elif word in LARGE_NUMBERS:
            total += (current or 1) * LARGE_NUMBERS[word]
            current = 0
        else:
            continue
        seen = True
    return Decimal(total + current) if seen else None


# Indian amounts are often spoken in lakhs (100,000) and crores (10,000,000).
CRORE = "करोड़|करोड़|करोड|कोटी"
THOUSAND = "हज़ार|हज़ार|हजार"
SCALE = rf"(?:(?:lakhs?|lacs?|crores?|thousand|million|hundred)\b|(?:लाख|{CRORE}|{THOUSAND}){INDIC_END})"
# Without a currency word, only lakh and crore clearly mean rupees.
RUPEE_SCALE = rf"(?:(?:lakhs?|lacs?|crores?)\b|(?:लाख|{CRORE}){INDIC_END})"
SCALES = {
    "hundred": 100, "thousand": 1_000, "lakh": 100_000, "lac": 100_000, "million": 1_000_000,
    "crore": 10_000_000, "लाख": 100_000, "करोड़": 10_000_000, "करोड़": 10_000_000,
    "करोड": 10_000_000, "कोटी": 10_000_000, "हज़ार": 1_000, "हज़ार": 1_000, "हजार": 1_000,
}
CURRENCY_BEFORE = r"INR|Rs\.?|USD|EUR|GBP|₹|\$|€|£|रु\.?"
CURRENCY_AFTER = (
    r"rupees?|rupaye|rupaiye|dollars?|euros?|pounds?|INR|USD|EUR|GBP|rs\b\.?"
    r"|रुपयांचे|रुपये|रुपए|रुपया"
)
AMOUNT = (
    rf"(?P<amount>(?P<pre>{CURRENCY_BEFORE})\s?(?P<n1>{NUMBER})(?:\s*(?P<s1>{SCALE}))?"
    rf"|(?P<n2>{NUMBER})\s*(?:(?P<s2>{SCALE})\s*)?(?P<post>{CURRENCY_AFTER})"
    # "2 lakh" on its own is still rupees.
    rf"|(?P<n3>{NUMBER})\s*(?P<s3>{RUPEE_SCALE})"
    rf"|(?P<w1>{NUMBER_WORDS})\s+(?P<wpost>rupees?|rupaye|dollars?|euros?|pounds?)\b"
    rf"|(?P<wpre>INR|Rs\.?|USD|EUR|GBP)\s+(?P<w2>{NUMBER_WORDS}))"
)

# Land measurements for the farm profile: field size and how far the boundary moved.
MEASURE_NUMBER = rf"(?:{NUMBER}|{NUMBER_WORDS})"
AREA_UNITS = {
    "acre": "acre", "acres": "acre", "एकर": "acre",
    "guntha": "guntha", "gunthas": "guntha", "gunthe": "guntha", "gunta": "guntha", "guntas": "guntha",
    "गुंठा": "guntha", "गुंठे": "guntha",
    "hectare": "hectare", "hectares": "hectare", "हेक्टर": "hectare",
}
LENGTH_UNITS = {
    "metre": "metre", "metres": "metre", "meter": "metre", "meters": "metre",
    "foot": "foot", "feet": "foot", "ft": "foot", "yard": "yard", "yards": "yard",
}
AREA = (
    rf"(?P<value>{MEASURE_NUMBER}\s*(?:(?:acres?|gunthas?|gunthe|guntas?|hectares?)\b"
    rf"|(?:एकर|गुंठा|गुंठे|हेक्टर){INDIC_END}))"
)
LENGTH = rf"(?P<value>{MEASURE_NUMBER}\s*(?:metres?|meters?|feet|foot|ft|yards?)\b)"
# Words just before an amount that mean money already paid or still owed.
# The invoice total is the original amount, so these go to the lawyer's notes.
PAYMENT_BEFORE = re.compile(
    r"\b(?:paid|pay|payment|received|receive|got|transferred|deposited|sent\s+me|advance"
    r"|balance|remaining|outstanding|owes?|owed|left|pending|partial|part|only|another|more)\b",
    re.IGNORECASE,
)
PAYMENT_AFTER = re.compile(
    r"^\s*(?:(?:was|were|has\s+been|have\s+been|is|are)\s+)?(?:still\s+)?"
    r"(?:paid|received|transferred|pending|outstanding|remaining|left|unpaid|as\s+(?:an\s+)?advance)\b",
    re.IGNORECASE,
)

NAME_WORD = r"[A-Z][A-Za-z'’-]+"
NOT_NAMES = {"Not", "Just", "Still", "Sorry", "Here", "Fine", "Okay", "Ok", "Calling", "Waiting", "Sure"}
PARTY_END = r"(?=\s+(?:for|on|and|by|via|in|at|last|about|which|who|but|dated|back|through|over)\b|[.,!?;]|$)"
# A company name, keeping a legal suffix whose abbreviation dots would otherwise end it.
COMPANY_SUFFIX = r"(?:Pvt\.?\s*Ltd|Private\s+Limited|Ltd|Limited|LLP|Inc|Co|Corp)\.?"
# The full stop of an abbreviation such as "Pvt." does not end the sentence.
ABBREVIATION_DOT = r"(?:(?<=Pvt)|(?<=Ltd)|(?<=Inc)|(?<=Co)|(?<=Corp))\."
PARTY = rf"(?P<value>[A-Za-z][\w&'’ -]{{1,75}}?(?:\s+{COMPANY_SUFFIX})?){PARTY_END}"

# Field key -> (label, patterns, follow-up question). The save handler only
# reads the label, so the patterns are free to change between versions.
FIELDS = {
    "client": ("Client name", (
        re.compile(r"(?i:\bmy\s+(?:full\s+)?name\s+is)\s+(?P<value>[A-Za-z][\w'’ -]{1,59}?)(?=\s+(?:and|from)\b|[.,!?]|$)"),
        re.compile(rf"(?i:\b(?:i\s+am|i'm|i’m|this\s+is))\s+(?P<value>{NAME_WORD}(?:\s+{NAME_WORD}){{0,3}})(?=\s+(?:and|from|here|speaking)\b|[.,!?]|$)"),
    ), "What is your full name?"),
    "other_party": ("Other party", (
        re.compile(rf"(?:sent|issued|raised|emailed)\s+(?:the|an|my|that|our)\s+invoice\s+to\s+{PARTY}", re.IGNORECASE),
        re.compile(rf"\binvoiced\s+{PARTY}", re.IGNORECASE),
        re.compile(rf"\bthe\s+(?:client|customer|company)\s+(?:is|was)\s+{PARTY}", re.IGNORECASE),
    ), "Who did you invoice?"),
    "amount": ("Invoice amount", (re.compile(AMOUNT, re.IGNORECASE),), "What amount and currency are on the invoice?"),
    "sent_date": ("Invoice sent on", (
        re.compile(rf"\b(?:sent|emailed|forwarded)\b(?P<gap>(?:[^.!?]|{ABBREVIATION_DOT}){{0,90}}?)(?:\b(?:on|dated)\s+(?:the\s+)?)?{ANY_DATE}", re.IGNORECASE),
    ), "On what date did you send the invoice?"),
    "due_date": ("Payment due on", (
        re.compile(rf"\bdue(?:\s+date)?(?:\s+(?:was|is))?\s+(?:on\s+|by\s+|before\s+)?(?:the\s+)?{ANY_DATE}", re.IGNORECASE),
        re.compile(rf"\b(?:pay|payment)\s+(?:me\s+)?(?:by|before)\s+(?:the\s+)?{ANY_DATE}", re.IGNORECASE),
    ), "What was the payment due date?"),
}

LAND_FIELDS = {
    "client": FIELDS["client"],
    "village": ("Village", (
        re.compile(r"\bvillage\s+(?:is|of|called)\s+(?P<value>[\w'’ -]{2,80}?)(?=\s+in\b|[.,!?]|$)", re.I),
        # "I am from Shirur village": the name is capitalised and comes right before "village".
        re.compile(r"(?i:\b(?:from|in|at|near)\s+)(?P<value>[A-Z][\w'’-]+(?:\s+[A-Z][\w'’-]+){0,2})\s+(?i:village)\b"),
    ), "Which village is your field in?"),
    "parcel": ("Gat or survey number", (re.compile(r"\b(?:gat|gut|survey)(?:\s+(?:number|no\.?))?\s+(?:is\s+)?(?P<value>\d{1,8}(?:[/-]\w{1,12})*)(?![\w/-])", re.I),), "Do you know the Gat or survey number from your papers?"),
    "issue": ("What changed", (re.compile(
        r"\b(?P<value>(?:my|the)\s+neighbou?r\s+(?:has\s+)?(?:moved|shifted|pushed|extended)\s+"
        r"(?:the|a|his|her|their|our)\s+(?:fence|boundary|wall|bund)[^.!?]{0,100})", re.I),), "What changed at the edge of your field?"),
    "observed_date": ("First noticed on", (re.compile(
        r"\b(?:first\s+)?(?:noticed|saw|spotted|found)"
        r"(?:\s+(?:it|this|that|(?:the|a)\s+(?:new\s+)?(?:fence|boundary|wall|bund|change)))?"
        rf"\s+on\s+{ANY_DATE}", re.I),), "When did you first see that the boundary had changed?"),
    "goal": ("What the farmer wants", (re.compile(r"\bI\s+(?:just\s+)?want\s+(?P<value>[^.!?]{3,110})", re.I),), "What would you like to happen next?"),
    # Asked after the scripted demo questions, so "Ask next" keeps the script order.
    "area": ("Field size", (re.compile(AREA, re.I),), "How big is your field, in acres or guntha?"),
    "distance": ("How far the boundary moved", (
        re.compile(rf"\b(?:moved|shifted|pushed|extended|encroached)\b[^.!?]{{0,60}}?\b(?:by\s+)?{LENGTH}", re.I),
        re.compile(rf"{LENGTH}\s+(?:inside|into|onto)\s+(?:my|our)\s+(?:field|land|farm|plot)\b", re.I),
    ), "About how far did the fence or boundary move?"),
}

INTAKE_PROFILES = {
    "invoice": ("Unpaid invoice", FIELDS),
    "land": ("Farm boundary dispute", LAND_FIELDS),
}


# Text between "sent" and a date that means the date belongs to something else.
INVOICE_REFERENCE = re.compile(r"\b(?:invoice|it)\b", re.IGNORECASE)
SENT_GAP_STOP = re.compile(
    r"\b(?:reminders?|follow[- ]?ups?|notices?|letters?|messages?|due|paid|payment|pay)\b", re.IGNORECASE
)


def month_number(word):
    """Month number for an English or Devanagari month name, or None."""
    word = word.casefold().rstrip(".")
    if word in INDIC_MONTHS:
        return INDIC_MONTHS[word]
    return MONTHS.get(word[:3]) if word.isascii() and word.isalpha() else None


def format_date(day):
    return f"{day.day} {day:%B %Y}"


def resolve_relative_date(value, today):
    """The calendar date a clear relative phrase points at, counted from today, or None."""
    words = value.casefold().split()
    offsets = {"yesterday": -1, "today": 0, "tomorrow": 1}
    if len(words) == 1 and words[0] in offsets:
        return today + timedelta(days=offsets[words[0]])
    if words == ["a", "week", "ago"]:
        return today - timedelta(days=7)
    if len(words) == 2 and words[1] in WEEKDAYS and words[0] in {"last", "next"}:
        target = WEEKDAYS.index(words[1])
        if words[0] == "last":
            return today - timedelta(days=(today.weekday() - target) % 7 or 7)
        return today + timedelta(days=(target - today.weekday()) % 7 or 7)
    # "this Friday", "last month" or "early November" can mean more than one day.
    return None


def parse_date(value):
    """Return an ISO date for a full date, or None if it is not a real date."""
    text = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", value.strip(), flags=re.IGNORECASE)
    text = re.sub(r"\bof\b", " ", text, flags=re.IGNORECASE).replace(",", " ").replace(".", " ")
    try:
        if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", value.strip()):
            year, month, day = map(int, m.groups())
        elif m := re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", value.strip()):
            day, month, year = map(int, m.groups())
            if day <= 12 and month <= 12 and day != month:
                return None
        elif m := re.fullmatch(r"(\d{1,2})\s+([^\s\d]+)\s+(\d{4})", " ".join(text.split())):
            day, month, year = int(m[1]), month_number(m[2]), int(m[3])
        elif m := re.fullmatch(r"([^\s\d]+)\s+(\d{1,2})\s+(\d{4})", " ".join(text.split())):
            day, month, year = int(m[2]), month_number(m[1]), int(m[3])
        else:
            return None
        return date(year, month, day).isoformat() if month else None
    except ValueError:
        return None


# Kept for callers of the earlier helper name.
date_key = parse_date


def parse_amount(match):
    """Return (currency, Decimal) so 'INR 18,000', '18,000 rupees' and '0.18 lakh' match."""
    symbol = (match["pre"] or match["post"] or match["wpre"] or match["wpost"] or "inr").casefold()
    currency = CURRENCY_CODES.get(symbol, symbol.upper())
    if words := match["w1"] or match["w2"]:
        value = words_to_number(words)
        return (currency, value.normalize()) if value else None
    number = (match["n1"] or match["n2"] or match["n3"] or "").replace(",", "")
    scale = (match["s1"] or match["s2"] or match["s3"] or "").casefold().rstrip("s")
    try:
        value = Decimal(number) * SCALES.get(scale, 1)
        return currency, value.normalize()
    except InvalidOperation:
        return None


def parse_measure(value, units):
    """('acre', Decimal('2')) for '2 acres' or 'two acres', so spellings of one size agree."""
    match = re.fullmatch(rf"({NUMBER}|{NUMBER_WORDS})\s*(\S+)", value.strip(), re.I)
    if not match or (unit := units.get(match[2].casefold())) is None:
        return None
    if number := words_to_number(match[1]):
        return unit, number.normalize()
    try:
        return unit, Decimal(match[1].replace(",", "")).normalize()
    except InvalidOperation:
        return None


def quote(text, start, end, width=200):
    """The sentence around a match, trimmed for display."""
    left = max(text.rfind(mark, 0, start) for mark in ".!?") + 1
    rights = [i for i in (text.find(mark, end) for mark in ".!?") if i != -1]
    right = min(rights) + 1 if rights else len(text)
    sentence = text[left:right].strip()
    return sentence if len(sentence) <= width else sentence[: width - 1].rstrip() + "…"


def clause_before(text, start, words=4):
    """The last few words before a match, inside the same clause."""
    clause = re.split(r"[.;!?,]|\b(?:and|but)\b", text[:start])[-1]
    return " ".join(clause.split()[-words:])


MEASURES = {"area": AREA_UNITS, "distance": LENGTH_UNITS}


def extract(key, text, fields=FIELDS, today=None):
    """Yield ('candidate', value, identity, span) or ('hint', message, span) for one statement.

    today is the day the statement was made. It is used to work out what a phrase
    such as "last Monday" points at, which the lawyer then confirms with the client.
    """
    for pattern in fields[key][1]:
        for match in pattern.finditer(text):
            span = match.span()
            if key in {"client", "other_party", "village", "parcel", "issue", "goal"}:
                value = match["value"].strip(" ,-'’")
                if key == "other_party":
                    # "Pvt. Ltd." at the end of a sentence: drop the full stop so both spellings agree.
                    value = value.rstrip(".")
                if key == "client" and value and value.split()[0] in NOT_NAMES:
                    continue
                if value:
                    yield "candidate", value, " ".join(value.casefold().split()), span
            elif key in MEASURES:
                value = " ".join(match["value"].split())
                identity = parse_measure(value, MEASURES[key])
                if identity is not None:
                    yield "candidate", value, identity, span
            elif key == "amount":
                value = match["amount"].strip()
                before = clause_before(text, match.start())
                after = text[match.end(): match.end() + 40]
                if PAYMENT_BEFORE.search(before) or PAYMENT_AFTER.search(after):
                    yield "hint", f"{value} sounds like a payment or balance, not the invoice total. Add it to the lawyer notes if it matters.", span
                    continue
                identity = parse_amount(match)
                if identity is not None:
                    yield "candidate", value, identity, span
            else:
                if key == "sent_date":
                    gap = match["gap"].strip()
                    if SENT_GAP_STOP.search(gap) or (gap and not INVOICE_REFERENCE.search(gap)):
                        continue
                value = match["date"].strip().rstrip(",")
                if not re.fullmatch(FULL_DATE, value, re.IGNORECASE):
                    message = f'"{value}" is not a full date. Ask for the day, month and year.'
                    if (resolved := resolve_relative_date(value, today or date.today())) is not None:
                        message += (
                            f" If it was said on {format_date(today or date.today())}, it means"
                            f" {format_date(resolved)}. Confirm that with the client."
                        )
                    yield "hint", message, span
                    continue
                identity = parse_date(value)
                if identity is None:
                    yield "hint", f'"{value}" is not a real calendar date or uses an ambiguous format. Ask the client to confirm it.', span
                    continue
                yield "candidate", value, identity, span


def suggestions(turns, agent_candidates=(), fields=FIELDS):
    """Build the lawyer's review form from the shared client statements."""
    form = {}
    for key, (label, _, question) in fields.items():
        candidates, hints = {}, []
        for number, turn in enumerate(turns, 1):
            if turn.get("speaker") == "lawyer":
                continue
            text = turn["text"]
            said_at = turn.get("received_at")
            today = date.fromtimestamp(said_at) if isinstance(said_at, (int, float)) else None
            seen_spans = []
            for kind, *rest in extract(key, text, fields, today):
                span = rest[-1]
                # Two patterns can hit the same words; keep the first reading.
                if any(span[0] < end and start < span[1] for start, end in seen_spans):
                    continue
                seen_spans.append(span)
                if kind == "hint":
                    hints.append({"turn": number, "text": rest[0]})
                    continue
                value, identity, _ = rest
                entry = candidates.setdefault(identity, {
                    "value": value, "turn": number, "turns": [], "quote": quote(text, *span),
                })
                if number not in entry["turns"]:
                    entry["turns"].append(number)
        for candidate in agent_candidates:
            if candidate["field"] != key:
                continue
            value, number = candidate["value"], candidate["turn"]
            if key == "amount":
                match = re.fullmatch(AMOUNT, value, re.IGNORECASE)
                identity = parse_amount(match) if match else None
            elif key in {"sent_date", "due_date", "observed_date"}:
                identity = parse_date(value)
            elif key in MEASURES:
                identity = parse_measure(value, MEASURES[key])
            else:
                identity = " ".join(value.casefold().split())
            if identity is None:
                continue
            entry = candidates.setdefault(identity, {
                "value": value, "turn": number, "turns": [], "quote": candidate["quote"],
            })
            if number not in entry["turns"]:
                entry["turns"].append(number)
        values = list(candidates.values())
        status = "missing" if not values else "suggested" if len(values) == 1 else "conflicting"
        form[key] = {
            "label": label,
            "status": status,
            "value": values[0]["value"] if status == "suggested" else "",
            "candidates": values,
            "hints": hints,
            "question": "" if status == "suggested" else question,
        }
    return form
