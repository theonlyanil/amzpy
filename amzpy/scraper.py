"""
Amazon Product Scraper Module
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

This is the main module for the Amazon Product API using curl_cffi.
It orchestrates the scraping workflow including:
- Managing sessions through AmzSession
- Fetching product details
- Searching for products
- Handling configuration

The AmazonScraper class provides a simple interface for users
while handling the complexity of Amazon's anti-bot measures underneath.
"""

import ast
import logging
from typing import Dict, Optional, List, Union, Any

from amzpy.session import AmzSession, DEFAULT_CONFIG
from amzpy.errors import AmzPyError
from amzpy.parser import (parse_product_page, parse_search_page, parse_pagination_url,
                          is_product_page, is_search_page)
from amzpy.utils import parse_amazon_url


logger = logging.getLogger(__name__)


def _parse_config_string(text: str) -> Dict:
    """Read 'NAME = value, NAME = value' where values are plain Python literals."""
    try:
        call = ast.parse(f"_({text})", mode="eval").body
        if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) \
                or call.args or any(k.arg is None for k in call.keywords):
            raise ValueError("expected NAME = value pairs")
        return {k.arg: ast.literal_eval(k.value) for k in call.keywords}
    except (SyntaxError, ValueError, TypeError) as e:
        raise ValueError(f"Invalid configuration string {text!r}: {e}. "
                         "Use 'NAME = value, NAME = value' with plain values.") from None


class AmazonScraper:
    """
    Main scraper class for Amazon product data using curl_cffi.
    
    This class provides a high-level interface to:
    - Fetch detailed information for individual products
    - Search for products and extract listings
    - Configure scraping behavior
    
    It handles browser impersonation, CAPTCHA avoidance, and parsing
    through the session and parser modules.
    
    Attributes:
        country_code (str): Amazon domain country code (e.g. "com", "in")
        session (AmzSession): Session manager for handling requests
        user_config (dict): User configuration parameters
    """

    def __init__(self, country_code: str = "com", impersonate: str = None, proxies: Optional[Dict] = None, **kwargs):
        """
        Initialize the Amazon scraper with the specified configuration.
        
        Args:
            country_code (str): Amazon domain country code (e.g. "com", "in")
            impersonate (str, optional): Browser to impersonate (e.g. "chrome119")
            proxies (Dict, optional): Proxy configuration for requests
            **kwargs: Additional configuration options (e.g. retries, delay, MAX_RETRIES, etc.)
        """
        self.country_code = country_code
        self.user_config = DEFAULT_CONFIG.copy()
        
        # Handle legacy/convenience parameter names
        if 'retries' in kwargs:
            self.user_config['MAX_RETRIES'] = kwargs.pop('retries')
        if 'delay' in kwargs:
            delay_val = kwargs.pop('delay')
            if isinstance(delay_val, (int, float)):
                self.user_config['DELAY_BETWEEN_REQUESTS'] = (delay_val, delay_val * 2)
            else:
                self.user_config['DELAY_BETWEEN_REQUESTS'] = delay_val
                
        if kwargs:
            self.user_config.update(kwargs)

        # Keep the config in step, so a later config() call doesn't reset the browser
        if impersonate:
            self.user_config['DEFAULT_IMPERSONATE'] = impersonate

        self.session = AmzSession(
            country_code=country_code,
            impersonate=impersonate,
            proxies=proxies,
            config=self.user_config
        )
        
        logger.debug(f"AmazonScraper initialized for amazon.{country_code}")
        
    def config(self, config_str: str = None, **kwargs) -> Dict:
        """
        Configure scraper parameters using either a string or keyword arguments.
        
        Examples:
            # Using string configuration
            scraper.config('MAX_RETRIES = 5, REQUEST_TIMEOUT = 30')
            
            # Using keyword arguments
            scraper.config(MAX_RETRIES=5, REQUEST_TIMEOUT=30)
        
        Args:
            config_str (str, optional): Configuration string in format 'PARAM1 = value1, PARAM2 = value2'
            **kwargs: Configuration parameters as keyword arguments
            
        Returns:
            Dict: Current configuration after updates
            
        Raises:
            ValueError: If config_str isn't 'NAME = value' pairs with plain values
        """
        # Process string configuration if provided
        if config_str:
            self.user_config.update(_parse_config_string(config_str))
        
        # Process keyword arguments if provided
        if kwargs:
            self.user_config.update(kwargs)
        
        # Update the session configuration
        self.session.update_config(**self.user_config)
        
        return self.user_config

    def get_product_details(self, url: str) -> Optional[Dict]:
        """
        Fetch and parse details for a product using its Amazon URL.
        
        This method:
        1. Parses the product URL to extract the ASIN
        2. Constructs a canonical product URL
        3. Fetches the product page HTML
        4. Parses the HTML to extract structured data
        
        Args:
            url (str): Amazon product URL (any format with a valid ASIN)
            
        Returns:
            Dict: Extracted product details (title, price, etc.)
            None: If the URL is invalid or the page can't be parsed
            
        Raises:
            AmazonBlockedError, AmazonRequestError: If the page can't be fetched
        """
        # Parse the URL to extract base_url and product_id (ASIN)
        parsed_info = parse_amazon_url(url)
        if not parsed_info:
            logger.warning(f"Invalid Amazon product URL: {url}")
            return None

        base_url, product_id = parsed_info
        product_url = f"{base_url}dp/{product_id}"  # Construct canonical URL
        logger.info(f"Fetching product data for ASIN: {product_id}")

        # Fetch the product page using the session
        response = self.session.get(product_url, is_valid=is_product_page)
        
        # Parse the product page HTML, passing country code for URL formatting
        product_data = parse_product_page(
            html_content=response.text,
            url=product_url,
            country_code=self.country_code
        )
        
        if not product_data:
            logger.warning(f"Failed to extract product data from: {product_url}")
            return None
            
        logger.info(f"Successfully extracted data for: {product_data.get('title', 'Unknown Product')[:50]}...")
        return product_data

    def search_products(self, query: str = None, search_url: str = None, max_pages: int = 1) -> List[Dict]:
        """
        Search for products on Amazon and extract product listings.
        
        This method supports two search approaches:
        1. Using a search query (e.g., "wireless headphones")
        2. Using a pre-constructed search URL (e.g., category pages, filtered searches)
        
        It will automatically paginate through results up to max_pages.
        
        Args:
            query (str, optional): Search query text (ignored if search_url is provided)
            search_url (str, optional): Pre-constructed search URL (takes precedence over query)
            max_pages (int): Maximum number of pages to scrape (default: 1)
            
        Returns:
            List[Dict]: List of product data dictionaries from search results
            Empty list: If no products are found
            
        Raises:
            AmazonBlockedError, AmazonRequestError: If a page can't be fetched.
            Products from earlier pages are in the error's partial_results.
        """
        # Validate that we have either a query or a search URL
        if not query and not search_url:
            logger.error("Error: Either a search query or search URL must be provided")
            return []
            
        # Construct search URL if only query was provided
        if not search_url and query:
            search_url = f"https://www.amazon.{self.country_code}/s?k={query.replace(' ', '+')}"
            
        logger.info(f"Starting product search: {search_url}")
        
        all_products = []  # Collect products from all pages
        current_url = search_url
        current_page = 1
        
        # Paginate through search results
        while current_url and current_page <= max_pages:
            logger.info(f"\nScraping search page {current_page}/{max_pages}: {current_url}")
            
            # Fetch the search page
            try:
                response = self.session.get(current_url, is_valid=is_search_page)
            except AmzPyError as error:
                error.partial_results = all_products
                raise
                
            # Parse products from the current page, passing country code for URL formatting
            base_url = f"https://www.amazon.{self.country_code}"
            products = parse_search_page(
                response.text, 
                base_url,
                country_code=self.country_code
            )
            
            # Check if we got valid results
            if not products:
                logger.info(f"No products found on page {current_page}")
                break
                
            logger.info(f"Found {len(products)} products on page {current_page}")
            all_products.extend(products)
            
            # Stop if we've reached the requested number of pages
            if current_page >= max_pages:
                break
                
            # Get URL for the next page
            next_url = parse_pagination_url(response.text, base_url)
            if not next_url:
                logger.info("No next page found. End of results.")
                break
                
            current_url = next_url
            current_page += 1
            
        logger.info(f"\nSearch completed. Total products found: {len(all_products)}")
        return all_products
