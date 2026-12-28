"""Developer tool: parse a downloaded official page without changing HA or its cache."""
import argparse
from pathlib import Path
from datetime import date
from dataclasses import replace
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from custom_components.water_bill.providers import PROVIDERS

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("region", choices=PROVIDERS)
    parser.add_argument("html", type=Path)
    parser.add_argument("--levy-html", type=Path, help="Optional official water fund page")
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    args = parser.parse_args()
    provider = PROVIDERS[args.region]
    result = provider.parse(args.html.read_text(encoding="utf-8"), args.as_of)
    if args.levy_html:
        result = replace(result, levy_rate=provider.parse_levy(args.levy_html.read_text(encoding="utf-8")), levy_source=provider.levy_source)
        result.validate()
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
