# Upstream tracking

| Field | Value |
|---|---|
| Upstream repo | https://github.com/stenzek/duckstation |
| Tracked branch | `master` |
| Pinned commit | `00a2f5a2ce023a2f180479a28a7b99d56cfa53f1` |
| Commit date | 2025-10-09 18:22:59 +1000 |
| Commit subject | FullscreenUI: Fix crash opening settings |
| Captured | 2026-11-15 |
| Qt requirement at pin | `find_package(Qt6 6.9.3 ...)` |
| Upstream HEAD at capture | `9b48ac6cdb7f9a2638c3701a4d257fe94276d139` (2026-11-15) |

## Why this commit, not HEAD

HEAD requires `Qt6 6.12.0`. The only Qt prebuilt releases whose libQt6Core links
against a glibc floor of 2.31 or lower:

| Qt | glibc floor (libQt6Core) |
|---|---|
| 6.9.3 | **2.28** |
| 6.10.2 | 2.34 |
| 6.12.0 (upstream deps pack) | 2.35 |

So the pin is the newest upstream commit that still builds against Qt 6.9.3.
Everything else in the dependency chain is either a focal (glibc 2.31) `.deb`
or built from source with `zig cc -target x86_64-linux-gnu.2.31`.

## Re-check for upstream updates

```bash
git ls-remote https://github.com/stenzek/duckstation HEAD
git log --oneline -1 --format='%h %ci %s'
# does the newer commit still allow Qt 6.9.3?
git show <sha>:CMakeModules/DuckStationDependencies.cmake | grep 'find_package(Qt6'
```

If upstream moves to a Qt that still ships a <=2.31 build, re-pin and rebuild.
