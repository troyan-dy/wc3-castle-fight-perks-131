# Castle Fight Perks Edition for Warcraft III 1.31.1

Automated Python build, verification, and release pipeline that adapts `Castle_Fight_Perks_Edition_v10.23.w3x` (Reforged 2.0.4.23556) to run natively on Warcraft III 1.31.1.

The pipeline preserves the original legal notice in `war3map.lua` lines 1 through 76, makes zero gameplay or cheat modifications, and keeps original map archives and extracted third-party assets out of Git.

## Compatibility transformations

- **Hash-preserving MPQ rebuild.** `tools/mpq_archive.py` retains all valid unencrypted unknown files at their original hash slots, replaces removed decoy slots with `HASH_DELETED`, deduplicates payloads, and repacks sectors at `65536` bytes.
- **Map header and terrain downgrade.** `tools/downgrade_formats.py` converts `war3map.w3i` from v31 to v28 (`script_language = 1` Lua, stripping Reforged flags above bit 15), `war3map.w3e` from v12 to v11, and `war3map.doo` from 54-byte skinned records to 50-byte 1.31.1 records.
- **Object data sanitization.** Converts `war3map.w3u`, `.w3t`, `.w3b`, `.w3d`, `.w3a`, and `.w3h` from v3 to v2, maps Reforged-only `w3a` bases (`AIss` to `AIsr`, `Aosp` and `AIme` to zero-evasion `ACev`), strips Reforged-only fields, and rewrites `.dds` paths to `.blp`.
- **Model and texture conversion.** Downgrades non-v800 `MDLX` models (`Storm.mdx` v1100 and `CC_CrystalFreeze.mdx` v1800) to v800, rewrites `.dds` texture references inside `TEXS` chunks to `.blp`, and encodes recovered `.dds` textures into `BLP1`.
- **Lua 1.31.1 shim.** `tools/lua_compat.py` injects a compatibility block before `--W3P` and `_g` capture, binds `_g` with `{__index = _G}` so `Blizzard.j` globals resolve after load, supplies `UnitAlive`, unit cost and build-time tables merged from `data/base_unit_costs_131.json` and `war3map.w3u`, guards `BlzGetUnitWeapon*Field` and `BlzSetUnitWeapon*Field` against units without attacks, stubs `BlzFrameSetLevel` to avoid a 1.31.1 crash, normalizes `.dds` in `BlzFrameSetTexture`, and provides `BoxedTextBackgroundTemplate` via `data/cfperks_compat.toc` and `data/cfperks_compat.fdf`.

## Prerequisites

- Python 3.12 with `Pillow`
- `wc3mcp` cached under `%LOCALAPPDATA%\uv\cache\archive-v0`
- Unmodified `Castle_Fight_Perks_Edition_v10.23.w3x` matching SHA-256 `3b4b3bc23c42d037cb1a922826316b41babab0b28e004998b42c23f15008e92f`
- Warcraft III 1.31.1 (`Warcraft III.exe`) for live runtime testing via `tools/live_test_131.py`

## Common commands

Check version, git state, build status, and deploy target.

```powershell
python tools/release.py status
```

Build and verify `build/CastleFight_Perks_131_v1.0.0.w3x`.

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

Deploy the verified map to `Documents\Warcraft III\Maps\Download` and archive older builds created by this pipeline.

```powershell
python tools/release.py deploy --prune-old --dry-run
python tools/release.py deploy --prune-old
```

Create a versioned release bundle in `dist/vX.Y.Z/`.

```powershell
python tools/release.py package
```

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
