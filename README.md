# Castle Fight Perks Edition for Warcraft III 1.31.1

[![Release](https://img.shields.io/github/v/release/troyan-dy/wc3-castle-fight-perks-131?style=flat-square)](https://github.com/troyan-dy/wc3-castle-fight-perks-131/releases/latest)
[![Tests](https://github.com/troyan-dy/wc3-castle-fight-perks-131/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/troyan-dy/wc3-castle-fight-perks-131/actions/workflows/test.yml)

Unofficial Warcraft III 1.31.1 port of Castle Fight: Perks Edition v10.23. The Python tools build the map from the original Reforged archive, verify it, and package a versioned release.

The pipeline preserves the original legal notice at the top of `war3map.lua` and keeps original map archives and extracted third-party assets out of Git.

## Download and play

1. Download the `.w3x` file from the [latest release](https://github.com/troyan-dy/wc3-castle-fight-perks-131/releases/latest).
2. Copy it to `Documents\Warcraft III\Maps\Download\`.
3. Open Warcraft III 1.31.1 and select **Castle Fight: Perks 1.31**. For solo play, enter `-fill1` during warmup to add a bot.

Each release includes `SHA256SUMS.txt` and `release-manifest.json`. Use `Get-FileHash` in PowerShell to check the downloaded map against the published SHA-256.

## Compatibility transformations

- **MPQ rebuild.** `tools/mpq_archive.py` compacts fully occupied tables with unambiguous file mappings. Unused slots stay traversable so files without known names remain accessible. The verifier compares each distinct hash, locale, platform, and payload with the source after format conversion.
- **Map header and terrain downgrade.** `tools/downgrade_formats.py` converts `war3map.w3i` from v31 to v28 (`script_language = 1` Lua, stripping Reforged flags above bit 15), `war3map.w3e` from v12 to v11, and `war3map.doo` from 54-byte skinned records to 50-byte 1.31.1 records.
- **Object data sanitization.** Converts `war3map.w3u`, `.w3t`, `.w3b`, `.w3d`, `.w3a`, and `.w3h` from v3 to v2, maps Reforged-only `w3a` bases (`AIss` to `AIsr`, `Aosp` and `AIme` to zero-evasion `ACev`), strips Reforged-only fields, and rewrites `.dds` paths to `.blp`.
- **Model and texture conversion.** Downgrades non-v800 `MDLX` models (`Storm.mdx` v1100 and `CC_CrystalFreeze.mdx` v1800) to v800, rewrites `.dds` texture references inside `TEXS` chunks to `.blp`, and encodes recovered `.dds` textures into `BLP1`.
- **Lua 1.31.1 shim.** `tools/lua_compat.py` resolves Blizzard globals after load, supplies missing unit cost and build-time queries, guards weapon-field calls on units without attacks, and emulates frame stacking and queued orders. The zero-sized console frame anchors custom menus while leaving battlefield clicks available. The draft panel stays hidden until voting and perk bans finish.

Warcraft III 1.31.1 lacks `BlzStartUnitAbilityCooldown`. Effects that start, extend or carry over cooldowns through that native can behave differently, including Sworn Marks, Snowveil Fountains, Echo Blink and Siren’s ability swap.

## Prerequisites

- Python 3.13
- Unmodified `Castle_Fight_Perks_Edition_v10.23.w3x` matching SHA-256 `3b4b3bc23c42d037cb1a922826316b41babab0b28e004998b42c23f15008e92f`
- Warcraft III 1.31.1 (`Warcraft III.exe`) for live runtime testing via `tools/live_test_131.py`

## Build from source

Place the original map in the Warcraft III download directory or set `CFPERKS_BASE_MAP` to its full path. From the repository root, run the following in PowerShell.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --no-deps -r requirements.txt
python tools/release.py package
```

The requirements pin [wc3mcp](https://github.com/BenqsXd/wc3-mcp) and the libraries used by its portable modules. Use `--no-deps` to omit the Windows editor and MCP server dependencies. GitHub Actions runs tests on Windows and Ubuntu. Two integration tests require the local base map and skip when it is absent.

## Common commands

Check version, git state, build status, and deploy target.

```powershell
python tools/release.py status
```

Build and verify the map for the version in `VERSION`.

```powershell
python tools/release.py build
python tools/release.py verify
```

Run unit tests.

```powershell
python -m unittest discover -s tests -v
```

Run live runtime verification inside Warcraft III 1.31.1.

```powershell
python tools/live_test_131.py
```

Use `--map <path>` to verify a particular build. The probe checks the vote and draft, a scripted construction and spell scenario, and autonomous construction by the East bot. `--unprobed-smoke` checks startup and crash logs using the exact built archive.

Deploy the verified map to `Documents\Warcraft III\Maps\Download` and archive older builds created by this pipeline.

```powershell
python tools/release.py deploy --prune-old --dry-run
python tools/release.py deploy --prune-old
```

## Publish a release

Install GitHub CLI and sign in with `gh auth login`. Add release notes under `## [Unreleased]` in `CHANGELOG.md`. Run `python tools/release.py bump patch` and commit the version, notes, and source changes. Start with a clean checkout of that commit.

```powershell
python -m unittest discover -s tests -v
python tools/release.py package
python tools/live_test_131.py
python tools/release.py tag
python tools/release.py publish-github
$tag = "v" + (Get-Content VERSION -Raw).Trim()
git push origin main "refs/tags/$tag"
python tools/release.py publish-github --execute
```

The preview validates the package in `dist/vX.Y.Z/`. Publication checks that the package, local tag, and pushed tag refer to the current commit. Add `--draft` to create a draft release.

## Configuration overrides

`tools/project_config.py` resolves local paths in order from explicit CLI flags, environment variables, `.cfperks.local.json`, and default Windows paths.

| Setting | Environment variable | Local JSON key |
| --- | --- | --- |
| Base map file | `CFPERKS_BASE_MAP` | `base_map` |
| WC3 deploy directory | `CFPERKS_WC3_MAPS_DIR` | `wc3_maps_dir` |
| WC3 1.31.1 executable | `CFPERKS_WC3_EXE` | `wc3_exe` |
| WC3 CustomMapData directory | `CFPERKS_WC3_CUSTOM_DATA` | `wc3_custom_data` |

## Directory layout

| Path | Role | Tracked in Git |
| --- | --- | --- |
| `VERSION` | Active SemVer string | Yes |
| `CHANGELOG.md` | Release notes source | Yes |
| `DECISION_LOG.md` | Framing and verification trail | Yes |
| `data/` | Base 1.31.1 unit stats JSON and compat FDF/TOC | Yes |
| `tools/` | MPQ repacker, downgraders, Lua shim, verifier, live test, release CLI | Yes |
| `tests/` | Unit tests for MPQ rebuild, binary downgrades, Lua shim, and release CLI | Yes |
| `.github/workflows/` | GitHub Actions CI test workflow | Yes |
| `build/` | Built `.w3x` maps, patched script dump, build manifest | No |
| `dist/` | Packaged release bundles and `SHA256SUMS.txt` | No |

## Credits and legal

The Python tools, compatibility FDF/TOC files, and test suite in this repository are licensed under the [MIT License](LICENSE). Original `Castle_Fight_Perks_Edition_v10.23.w3x` map content, scripts, and Warcraft III assets remain the property of their respective authors and Blizzard Entertainment.
