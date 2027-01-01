"""Offline tests for logging, config parsing, product fields and the command line."""
import contextlib
import csv
import io
import json
import logging
import os
import tempfile
import unittest
from unittest import mock

from amzpy import AmazonBlockedError
from amzpy import cli
from amzpy.parser import parse_product_page
from amzpy.utils import parse_count
from tests.test_offline import Response, scraper_returning, product_html, PRODUCT_URL

URL = "https://www.amazon.com/dp/B000000000"


@mock.patch("time.sleep", lambda s: None)
class Logging(unittest.TestCase):
    def test_library_prints_nothing(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            scraper = scraper_returning(Response(product_html("")))
            scraper.get_product_details(URL)
            scraper.config(MAX_RETRIES=2)
        self.assertEqual(out.getvalue(), "")

    def test_requests_are_logged_without_cookie_values(self):
        with self.assertLogs("amzpy", level="DEBUG") as logs:
            with mock.patch("curl_cffi.requests.cookies.Cookies.get_dict", return_value={"session-id": "SECRET"}):
                scraper_returning(Response(product_html(""))).get_product_details(URL)
        text = "\n".join(logs.output)
        self.assertIn(URL, text)
        self.assertNotIn("SECRET", text)

    def test_proxy_password_is_not_in_errors(self):
        failure = ConnectionError("cannot reach http://user:hunter2@proxy.example:8080")
        with self.assertLogs("amzpy", level="DEBUG") as logs:
            with self.assertRaises(Exception) as caught:
                scraper_returning(failure, failure).get_product_details(URL)
        self.assertNotIn("hunter2", str(caught.exception) + "\n".join(logs.output))


class Config(unittest.TestCase):
    def setUp(self):
        self.scraper = scraper_returning()

    def test_string_with_tuple(self):
        got = self.scraper.config("MAX_RETRIES = 5, DELAY_BETWEEN_REQUESTS = (3, 8), DEFAULT_IMPERSONATE = 'chrome119'")
        self.assertEqual((got["MAX_RETRIES"], got["DELAY_BETWEEN_REQUESTS"], got["DEFAULT_IMPERSONATE"]),
                         (5, (3, 8), "chrome119"))

    def test_code_is_rejected_and_not_run(self):
        for text in ["X = __import__('os').getcwd()", "__import__('os').getcwd()", "MAX_RETRIES", "A = 1); print(2"]:
            with self.subTest(text=text):
                with mock.patch("os.getcwd") as ran:
                    with self.assertRaises(ValueError):
                        self.scraper.config(text)
                ran.assert_not_called()


class ProductFields(unittest.TestCase):
    def test_counts(self):
        for text, expected in {"(100)": 100, "1,234 ratings": 1234, "(1.234)": 1234, "1,23,456 ratings": 123456,
                               "(2.1K)": 2100, "(1,5K)": 1500, "": None}.items():
            with self.subTest(text=text):
                self.assertEqual(parse_count(text), expected)

    def test_all_fields(self):
        images = json.dumps([{"hiRes": "https://i/1.jpg", "large": "https://i/1s.jpg"},
                             {"hiRes": None, "large": "https://i/2.jpg"}])
        html = product_html(
            '<div id="availability"><span> In stock </span><script>var a;</script></div>'
            '<span id="acrCustomerReviewText">(805)</span>'
            '<div id="feature-bullets"><ul><li><span>Fast chip</span></li><li><span> Long battery </span></li></ul></div>'
            '<a id="sellerProfileTriggerId">Acme Retail</a>'
            f"<script>var d = {{ 'colorImages': {{ 'initial': A.$.parseJSON('{images}')}} }};</script>")
        got = parse_product_page(html, PRODUCT_URL, "com")
        self.assertEqual(got["availability"], "In stock")
        self.assertEqual(got["reviews_count"], 805)
        self.assertEqual(got["features"], ["Fast chip", "Long battery"])
        self.assertEqual(got["images"], ["https://i/1.jpg", "https://i/2.jpg"])
        self.assertEqual(got["seller"], "Acme Retail")

    def test_missing_fields(self):
        got = parse_product_page(product_html(""), PRODUCT_URL, "com")
        self.assertEqual([got[k] for k in ("availability", "reviews_count", "features", "images", "seller")],
                         [None, None, [], [], None])


class FakeScraper:
    rows = [{"asin": "A1", "title": "=HYPERLINK(1)", "price": 2.5, "color_variants": [{"name": "red"}]},
            {"asin": "A2", "title": "plain, with comma", "badge": "Best"}]
    error = None

    def __init__(self, **kwargs):
        FakeScraper.kwargs = kwargs

    def search_products(self, query, max_pages):
        if self.error:
            raise self.error
        return self.rows

    def get_product_details(self, url):
        return None if url == "bad" else {"url": url, "price": 1.0}


@mock.patch("amzpy.cli.AmazonScraper", FakeScraper)
class CommandLine(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_search_json(self):
        code, out, _ = self.run_cli("search", "phone", "--country", "in", "--proxy", "http://p:1")
        self.assertEqual((code, json.loads(out)), (0, FakeScraper.rows))
        self.assertEqual(FakeScraper.kwargs, {"country_code": "in", "proxies": {"http": "http://p:1", "https": "http://p:1"}})

    def test_search_csv_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "out.csv")
            self.assertEqual(self.run_cli("search", "phone", "--format", "csv", "--output", path)[0], 0)
            with open(path, newline="", encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
        self.assertEqual(rows[0]["title"], "'=HYPERLINK(1)")  # never a spreadsheet formula
        self.assertEqual(json.loads(rows[0]["color_variants"]), [{"name": "red"}])
        self.assertEqual((rows[1]["title"], rows[1]["badge"]), ("plain, with comma", "Best"))

    def test_output_format_follows_file_name(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "out.csv")
            self.run_cli("search", "phone", "-o", path)
            with open(path, encoding="utf-8-sig") as f:
                self.assertTrue(f.readline().startswith("asin,title"))

    def test_block_keeps_partial_results_and_fails(self):
        error = AmazonBlockedError("blocked")
        error.partial_results = [{"asin": "A1"}]
        with mock.patch.object(FakeScraper, "error", error):
            code, out, err = self.run_cli("search", "phone")
        self.assertEqual((code, json.loads(out)), (1, [{"asin": "A1"}]))
        self.assertIn("blocked", err)

    def test_products_use_each_urls_country_and_report_failures(self):
        code, out, err = self.run_cli("product", "https://www.amazon.in/dp/B000000000", "bad")
        self.assertEqual(code, 1)
        self.assertEqual(len(json.loads(out)), 1)
        self.assertEqual(FakeScraper.kwargs["country_code"], "in")
        self.assertIn("bad", err)


if __name__ == "__main__":
    unittest.main()
