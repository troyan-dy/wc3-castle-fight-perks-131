# Decision Log: Castle Fight Perks Edition for Warcraft III 1.31.1

## Phase A Framing

- **Goal**: Adapt `Castle_Fight_Perks_Edition_v10.23.w3x` (SHA-256 `3b4b3bc23c42d037cb1a922826316b41babab0b28e004998b42c23f15008e92f`, Reforged 2.0.4.23556) to run natively on Warcraft III 1.31.1 (`C:\Program Files (x86)\wc3_2025\x86\Warcraft III.exe`) via a reproducible Python pipeline in `C:\Users\Дмитрий\Documents\castle-fight-perks-131`.
- **Falsifiable predicate**:
  1. `python tools/release.py verify` passes all MPQ, binary format, MDLX v800, and Lua compat checks.
  2. `python tools/live_test_131.py` launches the built `.w3x` in real WC3 1.31.1, executes `main()` with `main_ok=true` and zero Lua errors, creates `BoxedTextBackgroundTemplate` with a non-nil handle, resolves unit costs and `UnitAlive`, and produces visually clean screenshots without missing-texture green squares or fatal `War3Log.txt`/`FramedefErrors.log` errors.
  3. `python -m unittest discover -s tests -v` passes all unit tests with zero tracked `.w3x` or extracted third-party assets in Git.
- **Rigor level**: High. Automated unit tests per module plus real WC3 1.31.1 execution and screenshot inspection.
- **Non-negotiables**: Original legal notice in `war3map.lua` lines 1-76 preserved verbatim; zero gameplay/cheat changes; no original `.w3x` or extracted assets committed to Git.

## Baseline Facts (from read-only inspection)

- Source archive: 91,236,484 B, MPQ v0, `sector_size=16777216`, `hash_size=262144`, `blocks=65796`, 537 unique valid unencrypted spans.
- Binary versions: `w3i=31` (`script_language=1` Lua), `w3e=12`, `doo=8/11` (54B/record with skin), `w3u/w3t/w3b/w3d/w3a/w3h=3`.
- Models: 169 `MDLX` v800, 2 non-v800 (`Storm.mdx` v1100 at two spans, `CC_CrystalFreeze.mdx` v1800).
- Textures: 170 `BLP1`, 122 `DDS` (`DXT1`/`DXT5`, runtime rendering on 1.31.1 to be verified live in Step 6).
- Lua: 43,459 lines; line 103 captures 519 globals into `_g`, of which 4 WC3 natives (`UnitAlive`, `GetUnitBuildTime`, `GetUnitGoldCost`, `GetUnitWoodCost`) are missing in 1.31.1, plus `BlzGetUnitGoldCost`, `SUBANIM_TYPE_ALTERNATE`, and `BoxedTextBackgroundTemplate`.

## Execution Trail

| Step | Change | Verification | Verdict |
| --- | --- | --- | --- |
| 1. Scaffold repo | Initialized git repo, config, license, ignore rules | `project_config.py` base SHA-256 and `wc3_exe` check | VERIFIED |
| 2. MPQ rebuilder | Hash-preserving MPQ reader/rebuilder with `HASH_DELETED` | `tests/test_mpq_rebuild.py` (1 test, `Wc3Reader` parity) | VERIFIED |
| 3. Binary downgraders | `w3i`, `w3e`, `doo`, `objmods`, `mdx` v800 downgraders | `tests/test_downgrade_formats.py` (5/5 tests pass on synthetic + real v10.23) | VERIFIED |
| 4. Lua shim & costs | 1.31.1 CASC unit costs, FDF/TOC, Lua shim pre-`_g` | `tests/test_lua_compat.py` (3/3 pass, >1000 unit costs, notice intact) | VERIFIED |
| 5. Build/verify/release | `build_map.py`, `verify_map.py`, `release.py` | `build` (66,378,609 B, `mdx_downgraded=3`) + `verify` (`spans=544`, `unknown_slots=18055`, `mdx_v800=171`, `w3i=v28`, `w3e=v11`, `doo=1780`) | VERIFIED |
| 6. Live WC3 1.31.1 bisection & runtime fix | Fixed `Blizzard.j` load order (`_g` metatable `{__index=_G}`), `SetEnemyStartLocPrioCount`, `MathRound`, `BlzStartUnitAbilityCooldown`, `BlzUnitClearOrders`, `BlzGetEventIsAttack`, `__CF131_UAEN` weapon-field crash guards on attackless units (`e00E`), `BlzFrameSetLevel` crash stub, and `objmods` 1.31.1 sanitization | `live_test_131.py`: `main_ok=true`, `err_count=0`, `frame_boxed_ok=true`, `subanim_ok=true`, `units_total=35`, `perks_table_ok=true`, zero map FDF errors in `FramedefErrors.log`. Screenshot capture returned `blank_or_grab_failed` due to Windows desktop grab restriction. | VERIFIED (telemetry); INCONCLUSIVE (screenshots) |
| 6d. DDS to BLP1 conversion | Recovered 93 `.dds` paths, converted to `BLP1`, rewrote `.dds` refs in `objmods`, `MDLX` `TEXS`, Lua literals, and `BlzFrameSetTexture` | `build` (69,020,729 B, `dds_converted_to_blp=93`, `mdx_dds_rewritten=3`), `verify` (`spans=637`), `live_test_131.py` PASS (`main_ok=true`, `err_count=0`) | VERIFIED |
| 7. Final tests, deploy, package, commit | Unit tests (17/17), `README.md`, `deploy --prune-old`, `package`, clean `git commit` | `unittest discover` (17/17), `deploy`, `package` (`SHA256SUMS.txt`), `git status` clean | VERIFIED |
| 8. Live UI, `FourCC`, and `main()` speedup (v1.1.0) | Upgraded `live_test_131.py` to catch `BJDebugMsg`/`_g` errors; fixed WC3 1.31.1 2-return `FourCC` bug (`war3map.lua:34461`), `campaign.toc` CRLF blank line, `TableLayout.fdf` `UseActiveContext` removal, `BlzFrameGetChild*` / `BlzQueue*OrderById` shims, `udty` `'light'`->`'small'`, and `CFBuilding_CFBuilding_setup` `__CF131_UMETA` proxy fast-path (`data/base_unit_meta_131.json`) | `unittest` (20/20), `verify_map` PASS, `live_test_131.py` PASS (`main_sec=2.69s` vs `24.34s`, `err_count=0`, all 3 TOCs `true`, `ready_clicked=true`, Draft/Ban transition live) | VERIFIED |
| 9. Solo / lobby-bot Warmup abort & Round 1 startup (v1.1.1) | Root cause of 24-player leave / map end: `init_W3Champions` auto-starts 60s Warmup, `Qm` waits indefinitely on lobby `MAP_CONTROL_COMPUTER` players (`N4[pid]=false`), and `Cn` kicks all 24 players on `Wrc <= 0`. Wrapped `areAllPlayingReady`, `Cn`, and `autoPickAiAndAway` post-`main()` (after Wurst vtable setup) while resolving `rawCn` / updating `NewPerks_WarmupTimeoutOrig` so `NewPerks_InstallWarmupTimeoutHook` retry ticks never create mutual recursion. | `unittest` (21/21), `verify_map` PASS, `live_test_131.py --warmup-timeout` PASS (`rm=0`, `BanPhase=VOTE`), `live_test_131.py` PASS (`err_count=0`, `rm=0`, both castles + builders + East AI `lzb=true`/`fsm=PlanNext` live in Round 1) | VERIFIED |
