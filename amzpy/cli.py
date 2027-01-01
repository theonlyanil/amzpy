"""
Command line interface: search Amazon or fetch products as JSON or CSV.
"""

import argparse
import csv
import io
import json
import logging
import sys

from amzpy.errors import AmzPyError
from amzpy.scraper import AmazonScraper
from amzpy.utils import parse_amazon_url


def _parser() -> argparse.ArgumentParser:
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("-f", "--format", choices=["json", "csv"],
                        help="output format (default: from the --output file name, else json)")
    shared.add_argument("-o", "--output", help="write to this file instead of the screen")
    shared.add_argument("--proxy", help="proxy URL for all requests")
    shared.add_argument("-v", "--verbose", action="store_true", help="show request logs")

    parser = argparse.ArgumentParser(prog="amzpy", description="Scrape Amazon product data.")
    commands = parser.add_subparsers(dest="command", required=True)

    search = commands.add_parser("search", parents=[shared], help="search for products")
    search.add_argument("query")
    search.add_argument("-c", "--country", default="com", help="Amazon domain, such as com, in or co.uk")
    search.add_argument("-p", "--pages", type=int, default=1, help="number of result pages")

    product = commands.add_parser("product", parents=[shared], help="fetch products by URL")
    product.add_argument("urls", nargs="+", metavar="url")
    return parser


def _cell(value):
    """A CSV cell. Text from Amazon must never run as a spreadsheet formula."""
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def _render(rows: list, fmt: str) -> str:
    if fmt == "json":
        return json.dumps(rows, ensure_ascii=False, indent=2) + "\n"
    columns = list(dict.fromkeys(key for row in rows for key in row))
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows({key: _cell(value) for key, value in row.items()} for row in rows)
    return out.getvalue()


def _search(args, proxies):
    try:
        scraper = AmazonScraper(country_code=args.country, proxies=proxies)
        return scraper.search_products(query=args.query, max_pages=args.pages), False
    except AmzPyError as error:
        print(f"amzpy: {error}", file=sys.stderr)
        return error.partial_results, True


def _products(args, proxies):
    rows, failed, scrapers = [], False, {}
    for url in args.urls:
        parsed = parse_amazon_url(url)
        if not parsed:
            print(f"amzpy: not an Amazon product URL: {url}", file=sys.stderr)
            failed = True
            continue
        country = parsed[0].split("amazon.")[1].strip("/")
        try:
            if country not in scrapers:
                scrapers[country] = AmazonScraper(country_code=country, proxies=proxies)
            product = scrapers[country].get_product_details(url)
        except AmzPyError as error:
            print(f"amzpy: {error}", file=sys.stderr)
            failed = True
            continue
        if product:
            rows.append(product)
        else:
            print(f"amzpy: no product data for {url}", file=sys.stderr)
            failed = True
    return rows, failed


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    handler = logging.StreamHandler(sys.stderr)
    logger = logging.getLogger("amzpy")
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG if args.verbose else logging.ERROR)
    try:
        proxies = {"http": args.proxy, "https": args.proxy} if args.proxy else None
        rows, failed = (_search if args.command == "search" else _products)(args, proxies)
    finally:
        logger.removeHandler(handler)
        logger.setLevel(logging.NOTSET)

    fmt = args.format or ("csv" if (args.output or "").lower().endswith(".csv") else "json")
    if args.output:
        if rows or not failed:  # don't wipe an earlier file when nothing was fetched
            # utf-8-sig lets Excel read non-English CSV text
            encoding = "utf-8-sig" if fmt == "csv" else "utf-8"
            with open(args.output, "w", encoding=encoding, newline="") as f:
                f.write(_render(rows, fmt))
    else:
        sys.stdout.write(_render(rows, fmt))
    return 1 if failed else 0
