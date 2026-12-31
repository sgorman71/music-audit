# Changelog

## Unreleased

### Security

- Limit queue selection to known filters. Unknown labels fall back to Open. Strengthen tests for escaped metadata and invalid peak values.

### Added

- Validate dashboard scripts and run the core container tests on changes without publishing an image (`e8a1744`).

### Changed

- Publish tested AMD64 CPU model builds by commit SHA from main and promote their digests. Versioned releases retain their separate tag workflow and manual builds still provide test archives.

## Selected project history

### Added

- Scan a read-only music library, inspect flagged tracks and record listening decisions for later review (`de17d16`).
- Configure the library and working data locations at deployment time (`de17d16`).
