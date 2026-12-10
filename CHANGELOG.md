# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.1.1] - 2026-12-11

### Fixed
- Fixed solo/lobby-bot Warmup ready deadlock by wrapping `DraftController_DraftController_areAllPlayingReady` so ready checks only wait on human (`MAP_CONTROL_USER`) players in `M5`/`L5` instead of lobby Computer bots.
- Fixed solo 60-second Warmup timeout kicking all 24 players (`RemovePlayer` loop in `Cn` / `Bn.FDf`) by guarding solo matches (`humanCount <= 1`) to auto-start Ban/Draft cleanly.
- Added non-human draft auto-pick fallback (`DraftController_DraftController_autoPickAiAndAway`) so lobby Computer bots pick draft packs alongside filled AI.
- Installed `WARMUP_SOLO_TAIL_HOOK` post-`main()` (when Wurst `Bn`/`Lm` vtables are populated) and coordinated with `NewPerks_InstallWarmupTimeoutHook` retry ticks via `NewPerks_WarmupTimeoutOrig` to avoid mutual recursion.

### Changed
- Extended `tools/live_test_131.py` to test full solo-vs-bot Round 1 startup (`-rr2-fill1`, Warmup, Ban Vote, 6 Draft Picks, Round 1 castle/builder/AI verification) plus `--warmup-timeout` regression mode.

## [1.1.0] - 2026-12-11

### Fixed
- Eliminated `war3map.lua:34461` (`NewPerks_ExpansionForget`) nil indexing and multi-return `FourCC` array corruption by wrapping WC3 1.31.1 `FourCC` to return a single integer value.
- Fixed empty menu dialog boxes caused by `campaign.toc` missing CRLF trailing blank lines (`fix_toc_for_131`), `UseActiveContext,` breaking `TableLayout.fdf` child frames (`fix_fdf_for_131`), and eager `cfperks_compat.toc` overrides; added `BlzCreateFrameByType` fallbacks and `BlzFrameGetChild`/`BlzFrameGetChildrenCount` tracking.
- Added `BlzQueuePointOrderById`, `BlzQueueTargetOrderById`, and `BlzQueueImmediateOrderById` compat shims plus `udty` `'light'` to `'small'` normalization in `war3map.w3u`.

### Changed
- Added precomputed WC3 1.31.1 + `war3map.w3u` unit metadata (`data/base_unit_meta_131.json`, `__CF131_UMETA`) and `CFBuilding_CFBuilding_setup` proxy bypass, cutting `main()` initialization time from ~24s down to ~2.7s after pressing a key on the loading screen.
- Upgraded `tools/live_test_131.py` to hook `BJDebugMsg` / `DisplayTimedTextToPlayer` / `_g` callbacks, verify all TOCs/templates/menu button clicks, and enforce `main_sec < 12.0s`.

## [1.0.0] - 2026-12-10

### Added
- Reproducible Python pipeline adapting `Castle_Fight_Perks_Edition_v10.23.w3x` (Reforged 2.0.4.23556) to Warcraft III 1.31.1 (`CastleFight_Perks_131_v1.0.0.w3x`).
- Hash-preserving MPQ repacker (`tools/mpq_archive.py`) retaining all valid unencrypted unknown files while stripping decoy blocks and re-sectorizing to `65536`.
- Binary downgraders (`tools/downgrade_formats.py`) for `war3map.w3i` (v31 to v28), `war3map.w3e` (v12 to v11), `war3map.doo` (skin removal), `war3map.w3u/.w3t/.w3b/.w3d/.w3a/.w3h` (v3 to v2), and non-v800 `MDLX` models (`Storm.mdx`, `CC_CrystalFreeze.mdx`).
- Lua 1.31.1 compatibility shim (`tools/lua_compat.py`) injected before `_g` capture with `UnitAlive`, `GetUnitGoldCost`, `BlzGetUnitGoldCost`, `GetUnitWoodCost`, `GetUnitBuildTime`, `SUBANIM_TYPE_ALTERNATE`, and `BoxedTextBackgroundTemplate` FDF/TOC support.
- Read-only verifier, SemVer release CLI, and live WC3 1.31.1 runtime + visual screenshot test harness.
