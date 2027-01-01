# Changelog

All notable changes to AmzPy are listed here. Versions follow [Semantic Versioning](https://semver.org/).

## [1.1.0] - 2027-01-01

### Changed
- **Failures now raise errors.** A blocked page raises `AmazonBlockedError` and a network or HTTP error raises `AmazonRequestError`. Before, you got `None` or `[]`. Earlier search pages are kept in the error's `partial_results`.
- Cut-down pages with no product or result data are retried, then reported as blocked.

### Fixed
- European number formats: prices such as `1.299,99` were read wrongly or not at all.
- Star ratings written with a comma (`4,9 von 5`) lost their decimals.
- Products with no price of their own could get a price from a sponsored or similar item.
- Package metadata said MIT; the license is Non-Commercial.

## [1.0.3] - 2026-12-31
### Changed
- Removed the Proxy-Seller sponsorship from the README.

## [1.0.2] - 2026-12-18
### Changed
- Switched the license to non-commercial (personal, educational and scientific use only).

## [1.0.1] - 2026-12-08
### Fixed
- Proxies are applied before the first request, and proxy credentials are no longer logged.
- README image links and package contents.
