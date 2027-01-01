# Changelog

All notable changes to AmzPy are listed here. Versions follow [Semantic Versioning](https://semver.org/).

## [1.2.0] - 2027-01-01

### Added
- Product results include `availability`, `reviews_count`, `seller`, `features` and `images`.
- Command line: `python -m amzpy search` and `python -m amzpy product`, with JSON and CSV output.

### Changed
- **License:** using AI coding agents to write code that uses AmzPy now requires a permission token obtained through sponsorship.
- AmzPy no longer prints. It uses Python logging under the `amzpy` logger.
- `config("...")` accepts only plain values and raises `ValueError` otherwise.

### Fixed
- `config("...")` ran any code in the string.
- `config("...")` failed on values containing commas, such as `(3, 8)`.
- Cookie values are no longer written out, and proxy passwords are removed from network errors.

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
