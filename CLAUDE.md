# AmzPy

## Release rule
After each major code change (a fix, a feature or any change in behavior):

1. Add an entry to `CHANGELOG.md`.
2. Bump the version in both `setup.py` and `amzpy/__init__.py`: patch for fixes,
   minor for new features or changed behavior, major for large breaking changes.

## Tests
`python -m unittest tests.test_offline` runs without network access.
`tests/test_scraper.py` calls live Amazon.
