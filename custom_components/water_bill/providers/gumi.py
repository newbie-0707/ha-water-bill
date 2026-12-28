"""Gumi municipal HTML rate tables. Fail closed on unexpected page layout."""
from datetime import date
from html.parser import HTMLParser
import re

from ..model import Tariff, Tier

class TableReader(HTMLParser):
    """Only table rows/cells, with rowspan-expanded category cells."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.table = None
        self.row = None
        self.cell = None
        self.rowspan = 1
        self.colspan = 1

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table" and self.table is None:
            self.table = []
        elif tag == "tr" and self.table is not None:
            self.row = []
        elif tag in ("th", "td") and self.row is not None:
            self.cell = []
            self.rowspan = int(attrs.get("rowspan", 1))
            self.colspan = int(attrs.get("colspan", 1))
            if not 1 <= self.rowspan <= 100 or not 1 <= self.colspan <= 100:
                raise ValueError("Invalid span")
        elif tag == "br" and self.cell is not None:
            self.cell.append(" ")

    def handle_data(self, text):
        if self.cell is not None:
            self.cell.append(text)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append((" ".join("".join(self.cell).split()), self.rowspan, self.colspan))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            self.tables.append(self.table)
            self.table = None

def expand(rows):
    pending = {}
    output = []
    for row in rows:
        values = {}
        for col, (left, text) in list(pending.items()):
            values[col] = text
            if left == 1:
                del pending[col]
            else:
                pending[col] = (left - 1, text)
        col = 0
        for text, rowspan, colspan in row:
            while col in values:
                col += 1
            for idx in range(col, col + colspan):
                if idx in values:
                    raise ValueError("Overlapping table spans")
                values[idx] = text
                if rowspan > 1:
                    pending[idx] = (rowspan - 1, text)
            col += colspan
        if values:
            output.append([values.get(i, "") for i in range(max(values) + 1)])
    return output

CATEGORIES = {"가정용": "가정용", "일반용": "일반용", "욕탕용": "욕탕용"}
EXPECTED_DIAMETERS = ("13", "20", "25", "32", "40", "50", "80", "100", "150",
                      "200", "250", "300", "350", "400", "500", "600", "800+")
RATE = re.compile(r"\d{1,3}(?:,\d{3})*|\d+")
DATE = re.compile(r"(20\d{2})\s*[.년]\s*(\d{1,2})\s*월.*고지분부터")

def _rate(cell: str) -> int:
    if not RATE.fullmatch(cell):
        raise ValueError("Invalid numeric rate")
    return int(cell.replace(",", ""))

def _date_column(rows, today, prefix):
    if len(rows) < 3:
        raise ValueError("Missing tariff table rows")
    options = []
    for idx, text in enumerate(rows[1]):
        if idx < prefix or text == "비고":
            continue
        match = DATE.fullmatch(text)
        if not match:
            raise ValueError("Unrecognized tariff header")
        effective = date(int(match[1]), int(match[2]), 1)
        options.append((effective, idx))
    if not options or len({d for d, _ in options}) != len(options):
        raise ValueError("No unique effective rate columns")
    eligible = [entry for entry in options if entry[0] <= today]
    if not eligible:
        raise ValueError("No effective rate yet")
    return max(eligible)

def _tiers(rows, today):
    effective, col = _date_column(rows, today, 2)
    result = {category: [] for category in CATEGORIES}
    previous = {category: -1 for category in CATEGORIES}
    counts = {"가정용": 3, "일반용": 5, "욕탕용": 4}
    for row in rows[2:]:
        if not row or row[0] not in CATEGORIES:
            continue
        if len(row) != len(rows[1]):
            raise ValueError("Data/header length mismatch")
        key = CATEGORIES[row[0]]
        label = row[1].replace(",", "")
        finite = re.fullmatch(r"(\d+)\s*~\s*(\d+)\s*㎥\s*\((\d+)단계\)", label)
        final = re.fullmatch(r"(\d+)\s*㎥\s*이상\s*\((\d+)단계\)", label)
        if finite:
            start, end, stage = map(int, finite.groups())
        elif final:
            start, stage = map(int, final.groups())
            end = None
        else:
            raise ValueError("Unrecognized volume tier")
        if previous[key] is None or start != previous[key] + 1:
            raise ValueError("Missing/overlapping usage tier")
        if stage != len(result[key]) + 1 or (end is not None and end < start):
            raise ValueError("Invalid usage tier")
        previous[key] = end
        result[key].append(Tier(end, _rate(row[col])))
    if any(len(result[k]) != counts[k] for k in counts):
        raise ValueError("Missing or changed category tiers")
    return effective.isoformat(), {key: tuple(values) for key, values in result.items()}

def _fixed(rows, today):
    effective, col = _date_column(rows, today, 1)
    fixed = {}
    for row in rows[2:]:
        if len(row) != len(rows[1]):
            raise ValueError("Data/header length mismatch")
        m = re.fullmatch(r"(\d+)\s*mm\s*(이상)?", row[0])
        if not m:
            raise ValueError("Invalid meter diameter")
        key = m[1] + ("+" if m[2] else "")
        if key in fixed:
            raise ValueError("Duplicate meter diameter")
        fixed[key] = _rate(row[col])
    if set(fixed) != set(EXPECTED_DIAMETERS):
        raise ValueError("Missing/changed meter diameters")
    return effective.isoformat(), fixed

class GumiProvider:
    region = "kr_gyeongbuk_gumi"
    name = "경상북도 구미시"
    source = "https://www.gumi.go.kr/water/page.do?mid=25"
    levy_source = "https://waterpay.gumi.go.kr/waterpay/ncoe/info/guide.do?guideId=calculationStandardTable&tab=1"

    def parse_levy(self, document: str) -> int:
        """Read the specific official water-fund heading, not arbitrary digits."""
        parser = LevyHeadingReader()
        parser.feed(document)
        matches = []
        for heading in parser.headings:
            m = re.fullmatch(r"물이용부담금\s*:\s*톤당\s*([\d,]+)\s*원", heading)
            if m:
                matches.append(_rate(m[1]))
        if len(matches) != 1 or not 0 <= matches[0] <= 100_000:
            raise ValueError("Missing, ambiguous or invalid water fund rate")
        return matches[0]

    def parse(self, document: str, today: date) -> Tariff:
        reader = TableReader()
        reader.feed(document)
        found = {}
        for raw in reader.tables:
            if not raw or not raw[0]:
                continue
            header = re.sub(r"\s+", "", raw[0][0][0])
            key = {"업종별": "water", "구분업종별": "sewer", "구경별": "base"}.get(header)
            if key:
                if key in found:
                    raise ValueError("Ambiguous tariff table")
                found[key] = expand(raw)
        if set(found) != {"water", "sewer", "base"}:
            raise ValueError("Expected three Gumi tariff tables")
        wdate, water = _tiers(found["water"], today)
        sdate, sewer = _tiers(found["sewer"], today)
        bdate, base = _fixed(found["base"], today)
        tariff = Tariff(self.region, self.source, {"water": wdate, "sewer": sdate, "base": bdate},
                        water, sewer, base)
        tariff.validate()
        return tariff

class LevyHeadingReader(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.heading = None
        self.headings = []

    def handle_starttag(self, tag, attrs):
        if tag == "h4":
            self.heading = []
        elif tag == "br" and self.heading is not None:
            self.heading.append(" ")

    def handle_data(self, text):
        if self.heading is not None:
            self.heading.append(text)

    def handle_endtag(self, tag):
        if tag == "h4" and self.heading is not None:
            self.headings.append(" ".join("".join(self.heading).split()))
            self.heading = None
