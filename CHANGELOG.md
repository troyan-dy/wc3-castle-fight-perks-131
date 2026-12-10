# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.0] - 2026-12-10

### Added
- Reproducible Python pipeline adapting `Castle_Fight_Perks_Edition_v10.23.w3x` (Reforged 2.0.4.23556) to Warcraft III 1.31.1 (`CastleFight_Perks_131_v1.0.0.w3x`).
- Hash-preserving MPQ repacker (`tools/mpq_archive.py`) retaining all valid unencrypted unknown files while stripping decoy blocks and re-sectorizing to `65536`.
- Binary downgraders (`tools/downgrade_formats.py`) for `war3map.w3i` (v31 to v28), `war3map.w3e` (v12 to v11), `war3map.doo` (skin removal), `war3map.w3u/.w3t/.w3b/.w3d/.w3a/.w3h` (v3 to v2), and non-v800 `MDLX` models (`Storm.mdx`, `CC_CrystalFreeze.mdx`).
- Lua 1.31.1 compatibility shim (`tools/lua_compat.py`) injected before `_g` capture with `UnitAlive`, `GetUnitGoldCost`, `BlzGetUnitGoldCost`, `GetUnitWoodCost`, `GetUnitBuildTime`, `SUBANIM_TYPE_ALTERNATE`, and `BoxedTextBackgroundTemplate` FDF/TOC support.
- Read-only verifier, SemVer release CLI, and live WC3 1.31.1 runtime + visual screenshot test harness.
