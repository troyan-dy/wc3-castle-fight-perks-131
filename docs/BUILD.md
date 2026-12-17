[Castle Fight](../README.md) / [Первый матч](PLAY.md) / [Перки](PERKS.md)

# Build and release

Unofficial Warcraft III 1.31.1 port of Castle Fight: Perks Edition v10.23. The Python tools build the map from the original Reforged archive, verify it, and package a versioned release.

The pipeline preserves the original legal notice at the top of `war3map.lua` and keeps original map archives and extracted third-party assets out of Git.

## Russian edition

The default build creates **Castle Fight: Perks 1.31 RU**. Edit `data/ru_perk_names.json` and `data/ru_perks.json` for the cards, `data/ru_perks_ui.json` for the perk menus, and `data/ru_ui.json` and `data/ru_messages.json` for compiled Wurst text and Lua messages. In `data/ru_objects.json`, each `#` takes the next number from the source tooltip. Keep the order of numbers and object references. The bot parser accepts English commands and building names such as `bandit build ballista`.

The client displays [loading.webp](../data/loading.webp) at 4:3 through `LoadingScreen.mdx`. The builder packs it as `FullScreen.blp` and exports the [square thumbnail](../data/preview.webp) to `war3mapPreview.tga`. The verifier checks the texture link, decodes both images, and compares the gameplay minimap with the original archive.

For versions after v1.6.1 the builder adds the map version to both images before resizing. Keep the sources unnumbered. Leave room below the title on the thumbnail and in the lower right corner of the loading screen. The label uses the version selected for the build, including any prerelease suffix.

The [perk guide](PERKS.md) uses 64×64 screenshots of the icons rendered in Warcraft III 1.31.1. Each PNG in `docs/media/perks/` uses the perk ID from the draft catalog. The registry test checks the guide against the original map.

## Compatibility transformations

- **MPQ rebuild.** `tools/mpq_archive.py` compacts fully occupied tables with unambiguous file mappings. Unused slots stay traversable so files without known names remain accessible. The verifier compares each distinct hash, locale, platform, and payload with the source after format conversion.
- **Map header and terrain downgrade.** `tools/downgrade_formats.py` converts `war3map.w3i` from v31 to v28 (`script_language = 1` Lua, stripping Reforged flags above bit 15), `war3map.w3e` from v12 to v11, and `war3map.doo` from 54-byte skinned records to 50-byte 1.31.1 records.
- **Object data sanitization.** Converts `war3map.w3u`, `.w3t`, `.w3b`, `.w3d`, `.w3a`, and `.w3h` from v3 to v2, maps Reforged-only `w3a` bases (`AIss` to `AIsr`, `Aosp` and `AIme` to zero-evasion `ACev`), strips Reforged-only fields, and rewrites `.dds` paths to `.blp`.
- **Model and texture conversion.** Downgrades non-v800 `MDLX` models (`Storm.mdx` v1100 and `CC_CrystalFreeze.mdx` v1800) to v800, rewrites `.dds` texture references inside `TEXS` chunks to `.blp`, and encodes recovered `.dds` textures into `BLP1`.
- **Lua 1.31.1 shim.** `tools/lua_compat.py` resolves Blizzard globals after load, supplies missing unit cost and build-time queries, guards weapon-field calls on units without attacks, and emulates frame stacking and queued orders. The zero-sized console frame anchors custom menus while leaving battlefield clicks available. The draft panel stays hidden until voting and perk bans finish.

The 1.31.1 client returns zero for several weapon fields. The shim reads enabled attacks, types and ranges from the map and `data/base_unit_meta_131.json`. Its last three columns come from `Units/UnitWeapons.slk` in build 12164 and contain `atkType2`, `rangeN1` and `rangeN2`. Dice rolls and current attack intervals use the dedicated engine calls.

`tools/range_forms.py` and `data/range_forms.lua` handle range changes. Each earlier wave keeps its range. A player can have up to 16 different Sniper's Burden bonuses active at once for each unit type and tier. All 70 levels are available. When all 16 are occupied, a new distinct bonus and its attack speed penalty are skipped until a group dies. A separate form for every level exceeded the 32-bit client's memory during startup.

For cooldowns started by script, the shim disables the ability until the timer expires. The button can appear disabled without a radial countdown. The Wellspring Keeper's discount is included in the costs of its two spells.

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

The requirements pin [wc3mcp](https://github.com/BenqsXd/wc3-mcp) and the libraries used by its portable modules. Use `--no-deps` to omit the Windows editor and MCP server dependencies. GitHub Actions runs tests on Windows and Ubuntu. Tests that require the local base map skip when it is absent.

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
python tools/live_test_131.py --lobby-bots
python tools/live_test_131.py --custom-settings --screenshots
python tools/live_shuffle_131.py --screenshots
python tools/live_shuffle_131.py --team-size 3 --rounds 3
python tools/live_shuffle_131.py --fixed-teams
python tools/live_shuffle_131.py --uneven
python tools/live_shuffle_131.py --river --screenshots
python tools/live_perks_131.py
```

The isolated perk test checks damage, attack intervals, first attack distances, spell costs and cooldowns. Both scripts accept `--map <path>` and run one at a time.

The `--lobby-bots` probe configures one allied computer and two opponents before the map starts. It skips both the chat command and the fallback that adds a bot. It checks the 2v2 roster, the ban vote, draft picks and autonomous construction.

By default, the shuffle probe plays two accelerated drafts with three lobby bots. It checks builder positions, alliances, shared vision and control. Each bot must start a building from its current draft on its own side in every round. A teleport or a build order on the wrong side fails the check even if the engine rejects the order. The probe sets known kill and gold totals before awarding each round to the West, then reads the final table in the client. Use `--fixed-teams` to repeat the check without swapping sides.

Use `--team-size 3 --rounds 3` to play through two consecutive shuffles with five lobby bots. The probe compares each team with the previous round and checks the allies shown in the draft and the resource panel. Each bot starts with 250 gold and 125 lumber and must finish a building from its draft within 60 game seconds. After 30 seconds the probe logs the resources and the chosen building's cost for any bot still waiting. Use `--rounds 4` to test one more shuffle.

Use `--uneven` for one player against two bots. This checks control of the extra builder and the new teammate's draft and resource rows after the switch.

Use `--river` to check the world icons through both drafts. The probe moves the camera, passes map coordinates to the hover handler, reads tooltips for a building and a perk, and advances the scouting timer to check enemy visibility.

The builder creates flat MDX models for the texture paths in `data/river_icons.json`. These paths come from the draft building and perk catalogs in Warcraft III 1.31.1. The models reference the game's and map's existing icons. Entries with the same icon share a model.

The full match probe checks the vote and draft, a scripted construction and spell scenario, and autonomous construction by the East bot. `--custom-settings` clicks the warmup controls. At the start of the income timer, the probe checks both players' resources, the timer interval, the tax threshold, the win target and the round limit. `--unprobed-smoke` checks startup and crash logs using the exact built archive.

Install a verified map in `Documents\Warcraft III\Maps\Download`. Keep previous versions in place for replays.

```powershell
python tools/release.py deploy
```

To install each local release automatically, set `"deploy_on_package": true` in the ignored `.cfperks.local.json` file. A full `python tools/release.py package` then copies the verified map to `wc3_maps_dir` and checks its SHA-256. Plain builds and packages that skip the build or verification, or allow an unverified base, do not auto-install. The default is off for fresh checkouts and CI.

## Automatic builds and releases

Every push to `main` runs the Windows and Ubuntu tests. The map job then downloads the original archive from the **unpublished** `ci-base-v10.23` GitHub release draft, checks its SHA-256, reruns the tests with the original map and packages the verified build. Keep that draft private. Only the files in `dist/v*/` go into the Actions artifact.

With the same `VERSION`, download the build from the [workflow run](https://github.com/troyan-dy/wc3-castle-fight-perks-131/actions/workflows/test.yml). A manual run on `main` only builds the map.

To publish, add notes under `## [Unreleased]` in `CHANGELOG.md` and run `python tools/release.py bump patch`. This updates `VERSION`, the changelog, the download links in `README.md` and `docs/PLAY.md`, and the version in `docs/PERKS.md`. Commit these files together. An increase in `VERSION` on `main` creates the annotated tag and publishes the map, manifest and checksums.

If publication fails, inspect the failed step and any unfinished release draft before rerunning the original push workflow. The job refuses to move an existing tag or overwrite published files.

## Manual release recovery

Install GitHub CLI and sign in with `gh auth login`. Start with a clean checkout of the version commit already on `main`. Confirm that the automatic run has stopped and the release is missing.

```powershell
python -m unittest discover -s tests -v
python tools/release.py package
python tools/live_test_131.py
python tools/release.py tag
python tools/release.py publish-github
$tag = "v" + (Get-Content VERSION -Raw).Trim()
git push origin "refs/tags/$tag"
python tools/release.py publish-github --execute
```

The preview validates the package in `dist/vX.Y.Z/`. Publication checks that the package, local tag, and pushed tag refer to the current commit. Add `--draft` to create a draft release.

## Configuration overrides

`tools/project_config.py` resolves local paths in order from explicit CLI flags, environment variables, `.cfperks.local.json`, and default Windows paths.

| Path | Environment variable and JSON key |
| --- | --- |
| Base map | `CFPERKS_BASE_MAP`<br>`base_map` |
| Map folder | `CFPERKS_WC3_MAPS_DIR`<br>`wc3_maps_dir` |
| Game executable | `CFPERKS_WC3_EXE`<br>`wc3_exe` |
| Test output | `CFPERKS_WC3_CUSTOM_DATA`<br>`wc3_custom_data` |

## Directory layout

| Tracked path | Role |
| --- | --- |
| `VERSION` | Active SemVer string |
| `CHANGELOG.md` | Release notes source |
| `DECISION_LOG.md` | Verification history |
| `data/` | Unit stats and frame definitions |
| `docs/` | Guides and screenshots |
| `tools/` | Build, test, and release scripts |
| `tests/` | Automated tests |
| `.github/workflows/` | GitHub Actions |

Git ignores the generated map, script dump, and manifest in `build/`, and the release bundles in `dist/`.

## Credits and legal

The Python tools, compatibility FDF/TOC files, and test suite in this repository are licensed under the [MIT License](../LICENSE). Original `Castle_Fight_Perks_Edition_v10.23.w3x` map content, scripts, and Warcraft III assets remain the property of their respective authors and Blizzard Entertainment.
