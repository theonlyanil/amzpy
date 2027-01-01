"""
Amazon Session Manager Module
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

This module provides a robust session management system for Amazon scraping.
It handles:
- Browser impersonation with curl_cffi
- Request retries with intelligent backoff
- CAPTCHA/block detection and avoidance
- User-agent rotation with fake_useragent
- Proxy support
"""

import logging
import random
import re
import time
from typing import Callable, Dict, Optional

import curl_cffi.requests
from fake_useragent import UserAgent

from amzpy.errors import AmazonBlockedError, AmazonRequestError

logger = logging.getLogger(__name__)


def _redact(value) -> str:
    """Hide the user:password part of any URL, such as a proxy in a network error."""
    return re.sub(r"//[^/@\s]+@", "//***@", str(value))


# Default configuration (can be overridden by user)
DEFAULT_CONFIG = {
    'MAX_RETRIES': 3,
    'REQUEST_TIMEOUT': 25,
    'DELAY_BETWEEN_REQUESTS': (2, 5),
    'DEFAULT_IMPERSONATE': 'chrome120'  # part of curl_cffi's impersonation
}

# Default header template
DEFAULT_HEADERS = {
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
    'Accept-Language': 'en-US,en;q=0.9',
    'Upgrade-Insecure-Requests': '1',
    'Sec-Ch-Ua': '"Not_A Brand";v="8", "Chromium";v="120", "Google Chrome";v="120"',
    'Sec-Ch-Ua-Mobile': '?0',
    'Sec-Ch-Ua-Platform': '"Windows"',
    'Sec-Fetch-Dest': 'document',
    'Sec-Fetch-Mode': 'navigate',
    'Sec-Fetch-Site': 'none',
    'Sec-Fetch-User': '?1',
}


class AmzSession:
    """
    Enhanced session manager using curl_cffi for Amazon requests.
    
    This class implements sophisticated request handling including:
    - Browser fingerprint spoofing (via curl_cffi impersonation)
    - Randomized user agents (via fake_useragent)
    - CAPTCHA/anti-bot detection and avoidance
    - Intelligent retry logic with exponential backoff
    - Proxy support for IP rotation
    
    Attributes:
        country_code (str): Amazon domain country code (e.g., "com", "in", "co.uk")
        base_url (str): Constructed base URL for the Amazon domain
        session (curl_cffi.requests.Session): The curl_cffi session instance
        config (dict): Configuration parameters for request behavior
        ua_generator (UserAgent): User agent generator for browser fingerprinting
    """

    def __init__(self, country_code: str = "com", 
                 impersonate: str = None, 
                 proxies: Optional[Dict] = None,
                 config: Optional[Dict] = None):
        """
        Initialize the Amazon session manager.
        
        Args:
            country_code (str): Amazon domain country code (e.g. "com", "in")
            impersonate (str, optional): Browser to impersonate (e.g. "chrome119")
            proxies (Dict, optional): Proxy configuration for requests
            config (Dict, optional): Override default configuration parameters
        """
        # Initialize country and base URL
        self.country_code = country_code
        self.base_url = f"https://www.amazon.{self.country_code}/"
        
        # Set up configuration (with user overrides if provided)
        self.config = DEFAULT_CONFIG.copy()
        if config:
            self.config.update(config)
        
        # Initialize fake_useragent restricted to Chrome to match impersonation
        self.ua_generator = UserAgent(browsers=['Chrome'], os=['Windows', 'MacOS'])
        
        # Create curl_cffi session
        self.session = curl_cffi.requests.Session()
        
        # Set up headers with randomized user agent
        headers = DEFAULT_HEADERS.copy()
        headers['User-Agent'] = self.ua_generator.random
        self.session.headers = headers
        
        # Set browser impersonation if provided, otherwise use default
        self.session.impersonate = impersonate or self.config['DEFAULT_IMPERSONATE']

        # Configure proxies before any request, so the real IP is never used
        if proxies:
            self.session.proxies = proxies

        # Get and Set Cookies from the base URL
        try:
            self.session.get(self.base_url, headers=headers)
        except Exception as e:
            raise AmazonRequestError(f"Network error for {self.base_url}: {_redact(e)}") from None

        logger.debug("Session ready for amazon.%s, impersonating %s", country_code, self.session.impersonate)
        if proxies:
            logger.debug("Using proxies for: %s", ", ".join(proxies))  # never log credentials

    def get(self, url: str, headers: Optional[Dict] = None,
            is_valid: Optional[Callable[[str], bool]] = None) -> curl_cffi.requests.Response:
        """
        Perform a GET request using the curl_cffi session with smart retries.
        
        This method intelligently handles:
        - URL normalization (relative -> absolute)
        - Header merging
        - Random delays between requests
        - CAPTCHA and anti-bot detection
        - Automatic retries with exponential backoff
        - Error handling for network issues
        
        Args:
            url (str): URL to fetch (absolute or relative to base_url)
            headers (Dict, optional): Additional headers to merge with defaults
            
            is_valid (Callable, optional): Returns False if the HTML lacks the expected content
            
        Returns:
            curl_cffi.requests.Response: The successful response
            
        Raises:
            AmazonBlockedError: CAPTCHA, throttling or a page without the expected content
            AmazonRequestError: Network error or HTTP error status
        """
        # Normalize URL (handle both absolute and relative URLs)
        if not url.startswith("http"):
            if url.startswith("/"):
                url = f"{self.base_url.rstrip('/')}{url}"
            else:
                url = f"{self.base_url}{url}"

        # Merge headers with fresh random user agent for each request
        merged_headers = self.session.headers.copy()
        merged_headers['User-Agent'] = self.ua_generator.random
        if headers:
            merged_headers.update(headers)

        # Extract configuration for use in the retry loop
        max_retries = self.config['MAX_RETRIES']
        timeout = self.config['REQUEST_TIMEOUT']
        delay_range = self.config['DELAY_BETWEEN_REQUESTS']

        # Retry loop with exponential backoff
        for attempt in range(max_retries + 1):
            # Delay with some randomization (increases with each attempt)
            delay_factor = 1 + (attempt * 0.5)
            min_delay, max_delay = delay_range
            delay = random.uniform(min_delay * delay_factor, max_delay * delay_factor)
            
            logger.debug(f"Request attempt {attempt+1}/{max_retries+1}: GET {url} (delay: {delay:.2f}s)")
            time.sleep(delay)

            try:
                response = self.session.get(
                    url,
                    headers=merged_headers,
                    timeout=timeout,
                    allow_redirects=True
                )
            except Exception as e:
                logger.warning("Network error on attempt %s: %s", attempt + 1, _redact(e))
                if attempt == max_retries:
                    raise AmazonRequestError(f"Network error for {url}: {_redact(e)}") from None
                time.sleep(delay * 2)  # Longer delay after network error
                continue

            status = response.status_code
            if status in (429, 503):
                error = AmazonBlockedError(f"Amazon throttled the request (HTTP {status}): {url}")
            elif status >= 500:
                error = AmazonRequestError(f"HTTP {status} for {url}")
            elif status != 200:
                raise AmazonRequestError(f"HTTP {status} for {url}")  # retrying won't help
            else:
                if is_valid:
                    ok = is_valid(response.text)
                else:
                    ok = "captcha" not in response.text.lower() \
                        and "api-services-support@amazon.com" not in response.text
                if ok:
                    logger.debug(f"Request successful: {url} (Status: {status})")
                    return response
                error = AmazonBlockedError(f"CAPTCHA or incomplete page: {url}")

            logger.warning("%s (attempt %s of %s)", error, attempt + 1, max_retries + 1)
            if attempt == max_retries:
                raise error
            time.sleep(delay * 3)
        
    def update_config(self, **kwargs):
        """
        Update session configuration parameters.
        
        Args:
            **kwargs: Configuration key-value pairs to update
        """
        self.config.update(kwargs)
        if 'DEFAULT_IMPERSONATE' in kwargs:
            self.session.impersonate = kwargs['DEFAULT_IMPERSONATE']
        logger.debug(f"Updated session configuration: {kwargs}") 