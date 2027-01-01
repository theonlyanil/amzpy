"""Offline regression tests: small HTML samples, no network."""
import unittest
from unittest import mock

from amzpy import AmazonScraper, AmazonBlockedError, AmazonRequestError
from amzpy.parser import parse_product_page, parse_search_page
from amzpy.session import AmzSession
from amzpy.utils import parse_price, parse_rating

PRODUCT_URL = "https://www.amazon.de/dp/B000000000"


def search_html(price_text):
    return ('<div class="s-main-slot"><div data-component-type="s-search-result" data-asin="B000000000">'
            '<h2><a class="a-link-normal" href="/dp/B000000000"><span>x</span></a></h2>'
            f'<span class="a-price"><span class="a-offscreen">{price_text}</span></span></div></div>')


def price(text, extra=""):
    return f'<span class="a-price {extra}"><span class="a-offscreen">{text}</span></span>'


def product_html(body):
    return f'<span id="productTitle">x</span>{body}'


class PriceParsing(unittest.TestCase):
    def test_number_formats(self):
        cases = {
            "29,99 €": 29.99, "1.299,99 €": 1299.99, "26.500,35\xa0INR": 26500.35,
            "1\u202f299,00 €": 1299.0, "$1,299.99": 1299.99, "₹1,45,900.00": 145900.0,
            "￥1,200": 1200.0, "1.299 €": 1299.0, "£5": 5.0, "1.299.": 1299.0,
            "Currently unavailable": None,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_price(text), expected)

    def test_search_page_german_price(self):
        got = parse_search_page(search_html("1.299,99 €"), "https://www.amazon.de", "de")[0]
        self.assertEqual((got["price"], got["currency"]), (1299.99, "€"))

    def test_product_page_german_price(self):
        html = product_html('<div id="corePrice_feature_div"><span class="a-price">'
                            '<span class="a-price-symbol">€</span><span class="a-price-whole">1.299,</span>'
                            '<span class="a-price-fraction">99</span></span></div>')
        got = parse_product_page(html, PRODUCT_URL, "de")
        self.assertEqual((got["price"], got["currency"]), (1299.99, "€"))


class RatingParsing(unittest.TestCase):
    def test_languages(self):
        cases = {
            "4.5 out of 5 stars": 4.5, "4,9 von 5 Sternen": 4.9, "3,4 sur 5 étoiles": 3.4,
            "5,0 von 5 Sternen": 5.0, "4 out of 5 stars": 4.0, "5つ星のうち4.3": 4.3,
            "5 yıldız üzerinden 4,2": 4.2, "5つ星のうち4": 4.0, "4.1": 4.1, "": None,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_rating(text), expected)

    def test_german_search_and_product_pages(self):
        stars = '<span class="a-icon-alt">4,9 von 5 Sternen</span>'
        found = parse_search_page(search_html("1 €").replace("<h2>", stars + "<h2>"), "https://www.amazon.de", "de")
        self.assertEqual(found[0]["rating"], 4.9)
        html = product_html('<span id="acrPopover" title="4,9 von 5 Sternen"></span>')
        self.assertEqual(parse_product_page(html, PRODUCT_URL, "de")["rating"], 4.9)


class ProductPriceSource(unittest.TestCase):
    def test_ignores_carousel_price_when_unavailable(self):
        html = product_html('<div id="availability">Currently unavailable.</div>'
                            f'<div id="sp_detail">{price("₹91,899")}</div>')
        got = parse_product_page(html, PRODUCT_URL, "in")
        self.assertEqual((got["price"], got["currency"]), (None, None))

    def test_takes_own_price_not_earlier_or_list_price(self):
        html = product_html(f'<div id="sims">{price("$9.00")}</div>'
                            f'<div id="apex_desktop">{price("$50.00", "a-text-price")}{price("$40.00")}</div>')
        self.assertEqual(parse_product_page(html, PRODUCT_URL, "com")["price"], 40.0)

    def test_used_only_listing_keeps_its_price(self):
        html = product_html(f'<div id="usedBuySection">{price("₹6,911.98")}</div>')
        self.assertEqual(parse_product_page(html, PRODUCT_URL, "in")["price"], 6911.98)


class Response:
    def __init__(self, text, status_code=200):
        self.text, self.status_code = text, status_code


def scraper_returning(*responses):
    with mock.patch("curl_cffi.requests.Session.get", return_value=Response("")):
        scraper = AmazonScraper(retries=1, delay=0)
    scraper.session.session.get = mock.Mock(side_effect=list(responses))
    return scraper


@mock.patch("time.sleep", lambda s: None)
class Failures(unittest.TestCase):
    url = "https://www.amazon.com/dp/B000000000"

    def test_blocked_search_raises(self):
        page = Response("<html>Type the characters: captcha</html>")
        with self.assertRaises(AmazonBlockedError):
            scraper_returning(page, page).search_products("x")

    def test_search_with_no_matches_returns_empty(self):
        page = Response('<div class="s-main-slot">No results</div>')
        self.assertEqual(scraper_returning(page).search_products("x"), [])

    def test_cut_down_product_page_is_retried(self):
        scraper = scraper_returning(Response("<html>About this item</html>"),
                                    Response(product_html("")))
        self.assertEqual(scraper.get_product_details(self.url)["title"], "x")

    def test_cut_down_product_page_raises_after_retries(self):
        page = Response("<html>About this item</html>")
        with self.assertRaises(AmazonBlockedError):
            scraper_returning(page, page).get_product_details(self.url)

    def test_missing_product_raises_request_error(self):
        with self.assertRaises(AmazonRequestError):
            scraper_returning(Response("Not found", 404)).get_product_details(self.url)

    def test_word_captcha_in_a_good_page_is_fine(self):
        page = Response(product_html("<script>var captchaUrl;</script>"))
        self.assertEqual(scraper_returning(page).get_product_details(self.url)["title"], "x")

    def test_block_on_page_two_keeps_page_one(self):
        first = Response(search_html("$1.00") + '<a class="s-pagination-next" href="/s?page=2">n</a>')
        blocked = Response("captcha")
        with self.assertRaises(AmazonBlockedError) as caught:
            scraper_returning(first, blocked, blocked).search_products("x", max_pages=2)
        self.assertEqual(len(caught.exception.partial_results), 1)


if __name__ == "__main__":
    unittest.main()
