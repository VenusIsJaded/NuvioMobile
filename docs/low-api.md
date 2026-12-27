# Supporting Android 5.0 and 4.3

Status (2026-12-27): analysis only. The app still requires Android 7.0 (API 24).

## Direction

Keep the app logic in Kotlin rather than rewriting it in C++.

- **API 21-23:** keep the Compose UI, built against Compose 1.9.x as a separate legacy
  build, so the main build stays on 1.13.
- **API 18-20:** Compose does not run there. A second UI in Android Views is needed,
  sharing the Kotlin logic. About 101,000 lines (41%) of the Android Kotlin use Compose UI,
  and a rough text scan suggests much of the rest depends on those files, so they need
  untangling first.

Why not C++:

- It does not lower the floor. Libraries and native binaries set it, and native code is
  the harder part on old Android. UI, MediaCodec (before API 21), DRM and notifications
  are Java APIs that C++ would still have to call.
- Upstream made about 1,600 commits in the three months to 2026-12-27. A rewrite could
  not keep up, so parity would be lost.
- C++ would run CPU-heavy logic faster, especially on Dalvik (API 18-20). Use it for hot
  spots found by profiling.

## API 23 blockers

Even Android 6.0 needs `libmpv` and `libnuvio_engine` rebuilt: both use libc functions added
in API 24.

## API 21 blockers

| Blocker | Detail |
|---|---|
| Compose | 1.13 needs API 24, 1.10-1.12 need 23, 1.9.5 supports 21. Every `androidx.compose` class or function name the app imports was found in 1.9.5 / material3 1.4.0, apart from a few annotations in modules not scanned. Wildcard imports and signatures were not checked. |
| navigation3 | No release supports API 21 (8 files use it). |
| Native libraries | 14 of 22 (armeabi-v7a) cannot load: FFmpeg (8, including `ffmpegJNI`), mpv, player, quickjs, the two Nuvio engines and androidx graphics-path. Causes are GNU-only hash tables and newer libc symbols. mpv also links Vulkan (API 24). |
| Forked AARs | media3 `decoder-ffmpeg` and `nuvio-engine` declare minSdk 24. No source for the media3 or quickjs forks was found under NuvioMedia. |
| Certificates | `network_security_config` is ignored before API 24, so the bundled Let's Encrypt roots must be trusted in code. |

Newest releases that support API 21: activity 1.11.0, core 1.17.0, lifecycle 2.9.4,
media3 1.8.1, work 2.10.5, coil 3.4.0.

## Additionally for API 18-20

- NDK r23c (later NDKs cannot target 18).
- Older libraries: activity 1.8.2, core 1.12.0, media3 1.2.1, work 2.9.1, appcompat 1.6.1,
  recyclerview 1.3.2. Coil 3 has no build for 18, so image loading needs a replacement.
- FFmpeg's `libavcodec` links `libmediandk` (API 21), so it needs a rebuild without it.
- TLS 1.2 is off by default before API 20 (enable it, or bundle Conscrypt).

## Prerequisite

A working CI build (`docs/ci/verify-android.yml`). These changes swap UI toolkit versions
and native binaries, so they cannot be written responsibly without compiling them.
