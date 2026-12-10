# Upstream tracking

| Field | Value |
|---|---|
| Upstream repo | https://github.com/stenzek/duckstation |
| Tracked branch | `master` |
| Pinned commit | `00a2f5a2ce023a2f180479a28a7b99d56cfa53f1` |
| Commit date | 2025-10-09 18:22:59 +1000 |
| Commit subject | FullscreenUI: Fix crash opening settings |
| Qt requirement at pin | `find_package(Qt6 6.9.3 ...)` |
| Upstream HEAD re-checked | `16436dbc8` (2026-12-09) — requires `Qt6 6.12.1` |

## Target

**glibc 2.31 (Ubuntu 20.04). Non-negotiable.** Not 2.34, not 2.35.

## Why this commit, not HEAD

HEAD requires `Qt6 6.12.1`. Per the Qt docs, Linux binaries link against glibc
2.34 from **Qt 6.10 onward**; only Qt 6.8/6.9 still ships a 2.28 floor.

| Qt | glibc floor (libQt6Core) |
|---|---|
| 6.9.3 | **2.28** |
| 6.10.2 | 2.34 |
| 6.12.1 | 2.35 |

Cross-checked the dependency bump history: `cd37cd741` ("Deps: Update to Qt
6.10.0") is the immediate successor of a commit one step after this pin, and it
raises the requirement to `Qt6 6.10.0`. There is no upstream commit between
`00a2f5a2c` and `cd37cd741`, so the pin is exactly the newest upstream state
that still accepts Qt 6.9.3.

Everything else in the chain is either a focal `.deb` or built from source with
`zig cc -target x86_64-linux-gnu.2.31`.

## What was needed to make the pin build

See the commit "Build against glibc 2.31: fix the libstdc++ ABI mismatch".

- `tools/zcxx231-gcc9` — compile against libstdc++ 9 headers (focal), not 11.
  Prebuilt Qt was built against libstdc++ 9; using newer headers emits ABI
  symbols the runtime does not export (`basic_string::reserve()`,
  `basic_stringstream::str() const&`) and the link fails.
- `tools/cxx-shim/` — minimal C++20 backports for libstdc++ 9: `<span>`,
  `<numbers>`, `<bit>`, `<version>`, `<string_view>`, `<algorithm>`.
- `tools/fetch-focal-libs.py`, `tools/make-release-231.sh` — assemble a
  relocatable bundle and refuse to publish if any referenced glibc symbol
  version exceeds 2.31.

Recorded result: 84 shared objects, 0 unresolved, ceiling **2.30**.

## Re-check for upstream updates

```bash
git fetch upstream master
git log --oneline -1 upstream/master
git show upstream/master:CMakeModules/DuckStationDependencies.cmake | grep 'find_package(Qt6'
```

If the requirement is still `>= 6.9.3` and the new commits do not need a newer
Qt, the pin can move. If it reads 6.10 or later, **do not** take it — that
crosses into glibc 2.34 and is out of scope for this fork.

## Release

```bash
./tools/zcxx231-gcc9 ...            # via build231, see build notes
./tools/make-release-231.sh <version>
```

Output lands in `hasil/V<version>/` (gitignored): the staged bundle, a
`.tar.zst`, `SHA256SUMS` and `BUILD-INFO.txt`.
