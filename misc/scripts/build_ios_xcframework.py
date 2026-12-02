#!/usr/bin/env python3
"""Build and validate Godot 3 iOS static XCFrameworks with Apple's toolchain."""

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import plistlib
import shlex
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "bin" / "ios-xcframework"
SLICE_IDS = ("device-arm64", "simulator-arm64", "simulator-x86_64")
VARIANTS = {"debug": "release_debug", "release": "release"}
MIN_IOS = "15.0"
BUNDLE_NAME = "Godot-3.6.3-iOS-XCFrameworks"


def run(*args, capture=False, cwd=ROOT):
    args = [str(arg) for arg in args]
    print("+ " + shlex.join(args), flush=True)
    result = subprocess.run(args, cwd=cwd, check=True, text=True, stdout=subprocess.PIPE if capture else None)
    return result.stdout.strip() if capture else None


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def source_info():
    return {
        "commit": run("git", "rev-parse", "HEAD", capture=True),
        "ref": os.environ.get("GITHUB_REF", run("git", "rev-parse", "--abbrev-ref", "HEAD", capture=True)),
        "tracked_changes": bool(run("git", "status", "--porcelain", "--untracked-files=no", capture=True)),
        "repository": os.environ.get("GITHUB_REPOSITORY", run("git", "remote", "get-url", "origin", capture=True)),
    }


def toolchain_info(sdk):
    return {
        "xcode": run("xcodebuild", "-version", capture=True),
        "sdk": sdk,
        "sdk_version": run("xcrun", "--sdk", sdk, "--show-sdk-version", capture=True),
        "sdk_build": run("xcrun", "--sdk", sdk, "--show-sdk-build-version", capture=True),
        "clang": run("xcrun", "--sdk", sdk, "clang", "--version", capture=True),
    }


def validate_archive(path, architectures, platform):
    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError("Missing or empty archive: " + str(path))
    actual = set(run("xcrun", "lipo", "-archs", path, capture=True).split())
    if actual != set(architectures):
        raise RuntimeError("Unexpected architectures in %s: %s" % (path, sorted(actual)))
    expected_platforms = {"2", "IOS"} if platform == "device" else {"7", "IOSSIMULATOR"}
    for arch in architectures:
        # otool understands archive members, unlike vtool. Stream its output to
        # avoid retaining the load commands of every engine object in memory.
        process = subprocess.Popen(
            ["xcrun", "otool", "-arch", arch, "-l", str(path)], stdout=subprocess.PIPE, text=True
        )
        platforms = set()
        minimums = set()
        sections = set()
        command = ""
        for line in process.stdout:
            fields = line.split()
            if len(fields) != 2:
                continue
            key, value = fields
            if key == "cmd":
                command = value
            elif key == "platform" and command == "LC_BUILD_VERSION":
                platforms.add(value.upper())
            elif key == "minos" and command == "LC_BUILD_VERSION":
                minimums.add(value)
            elif key == "sectname":
                sections.add(value)
        process.stdout.close()
        if process.wait() != 0:
            raise RuntimeError("otool failed for " + str(path))
        if not platforms or not platforms.issubset(expected_platforms):
            raise RuntimeError("Wrong Mach-O platform for %s/%s: %s" % (path, arch, sorted(platforms)))
        if minimums != {MIN_IOS}:
            raise RuntimeError("Unexpected deployment targets for %s/%s: %s" % (path, arch, sorted(minimums)))
        if not {"__debug_info", "__debug_line"}.issubset(sections):
            raise RuntimeError("DWARF debug information is missing from %s/%s" % (path, arch))
    print("Validated %s: %s, %s, iOS %s, DWARF present" % (path.name, architectures, platform, MIN_IOS))


def compile_plugin_hooks(directory, sdk, arch):
    # The exporter writes these app-owned C++ hooks into dummy.cpp. Compile
    # them separately with an explicit language and check the actual Mach-O
    # symbols before spending time on the engine. Never add them to its archive.
    source = directory / "dummy.cpp"
    obj = directory / "dummy.o"
    source.write_text(
        '#include "platform/iphone/api/api.h"\n'
        "void godot_ios_plugins_initialize() {}\n"
        "void godot_ios_plugins_deinitialize() {}\n",
        encoding="utf-8",
    )
    minimum = "-miphoneos-version-min=" if sdk == "iphoneos" else "-mios-simulator-version-min="
    run(
        "xcrun",
        "--sdk",
        sdk,
        "clang++",
        "-x",
        "c++",
        "-std=c++14",
        "-c",
        "-arch",
        arch,
        "-isysroot",
        run("xcrun", "--sdk", sdk, "--show-sdk-path", capture=True),
        minimum + MIN_IOS,
        "-DIPHONE_ENABLED",
        "-I",
        ROOT,
        source,
        "-o",
        obj,
    )
    symbols = {line.split()[-1] for line in run("xcrun", "nm", "-gU", obj, capture=True).splitlines() if line.split()}
    expected = {"__Z28godot_ios_plugins_initializev", "__Z30godot_ios_plugins_deinitializev"}
    if not expected.issubset(symbols):
        raise RuntimeError("Wrong C++ ABI for temporary app hooks: " + str(sorted(symbols)))
    print("Validated temporary app hook C++ ABI: %s/%s" % (sdk, arch), flush=True)
    return obj


def link_smoke_test(archive, sdk, arch):
    # Resolve the real engine entry point and Objective-C classes. This catches
    # incomplete archives and device/simulator mismatches without signing or
    # claiming that a simulator/device runtime test has been performed.
    minimum = "-miphoneos-version-min=" if sdk == "iphoneos" else "-mios-simulator-version-min="
    frameworks = (
        "UIKit",
        "Foundation",
        "CoreFoundation",
        "CoreGraphics",
        "CoreMotion",
        "CoreHaptics",
        "QuartzCore",
        "OpenGLES",
        "AudioToolbox",
        "AVFoundation",
        "AVFAudio",
        "CoreAudio",
        "GameController",
        "Security",
        "SystemConfiguration",
        "CoreMedia",
        "CoreVideo",
        "MediaPlayer",
    )
    with tempfile.TemporaryDirectory(prefix="godot-ios-link-") as temporary:
        plugin_hooks = compile_plugin_hooks(Path(temporary), sdk, arch)
        args = [
            "xcrun",
            "--sdk",
            sdk,
            "clang++",
            "-arch",
            arch,
            "-isysroot",
            run("xcrun", "--sdk", sdk, "--show-sdk-path", capture=True),
            minimum + MIN_IOS,
            "-Wl,-u,_main",
            "-Wl,-ObjC",
            str(plugin_hooks),
            str(archive),
            "-lz",
            "-liconv",
            "-o",
            str(Path(temporary) / "godot-link-smoke"),
        ]
        for framework in frameworks:
            args.extend(["-framework", framework])
        run(*args)


def build(platform, arch):
    slice_id = platform + "-" + arch
    if slice_id not in SLICE_IDS:
        raise RuntimeError("Unsupported slice: " + slice_id)
    sdk = "iphoneos" if platform == "device" else "iphonesimulator"
    info = source_info()
    if info["tracked_changes"]:
        raise RuntimeError("Commit tracked source changes before building a traceable XCFramework.")
    compiler = Path(run("xcrun", "--sdk", sdk, "--find", "clang", capture=True))
    sdk_path = run("xcrun", "--sdk", sdk, "--show-sdk-path", capture=True)
    jobs = int(os.environ.get("IOS_BUILD_JOBS", min(os.cpu_count() or 2, 4)))
    if jobs < 1:
        raise RuntimeError("IOS_BUILD_JOBS must be positive.")
    directory = OUTPUT / "slices" / ("godot-ios-slice-" + slice_id)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "BUILD_INFO.json").unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(prefix="godot-ios-preflight-") as temporary:
        compile_plugin_hooks(Path(temporary), sdk, arch)
    commands = []
    checksums = {}
    for variant, target in VARIANTS.items():
        command = [
            sys.executable,
            "-m",
            "SCons",
            "-j" + str(jobs),
            "platform=iphone",
            "tools=no",
            "target=" + target,
            "arch=" + arch,
            "ios_simulator=" + ("no" if platform == "device" else "yes"),
            "debug_symbols=yes",
            "lto=none",
            "werror=no",
            "optimize=speed",
            "IPHONEPATH=" + str(compiler.parents[2]),
            "IPHONESDK=" + sdk_path,
        ]
        run(*command)
        commands.append(command)
        suffix = ".opt.debug" if variant == "debug" else ".opt"
        if platform == "simulator":
            suffix += "." + arch + ".simulator"
        else:
            suffix += "." + arch
        library = ROOT / "bin" / ("libgodot.iphone" + suffix + ".a")
        validate_archive(library, [arch], platform)
        link_smoke_test(library, sdk, arch)
        destination = directory / ("libgodot." + variant + ".a")
        shutil.copy2(library, destination)
        checksums[destination.name] = sha256(destination)
    metadata = {
        "source": info,
        "platform": platform,
        "architecture": arch,
        "minimum_ios": MIN_IOS,
        "toolchain": toolchain_info(sdk),
        "scons": run(sys.executable, "-m", "SCons", "--version", capture=True),
        "commands": commands,
        "sha256": checksums,
        "link_smoke_tests": "passed for debug and release",
        "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "run_url": "%s/%s/actions/runs/%s"
        % (
            os.environ.get("GITHUB_SERVER_URL", "https://github.com"),
            os.environ.get("GITHUB_REPOSITORY", "devrmbgames-jpg/godot-tvos"),
            os.environ.get("GITHUB_RUN_ID", "local"),
        ),
    }
    write_json(directory / "BUILD_INFO.json", metadata)


def validate_xcframework(path):
    with (path / "Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    libraries = info.get("AvailableLibraries", [])
    if len(libraries) != 2:
        raise RuntimeError("XCFramework must have exactly device and simulator libraries: " + str(path))
    seen = set()
    for entry in libraries:
        variant = entry.get("SupportedPlatformVariant", "device")
        archs = ["arm64"] if variant == "device" else ["arm64", "x86_64"]
        if entry.get("SupportedPlatform") != "ios" or variant not in ("device", "simulator") or variant in seen:
            raise RuntimeError("Unexpected XCFramework platform: " + str(entry))
        if set(entry.get("SupportedArchitectures", [])) != set(archs):
            raise RuntimeError("Unexpected XCFramework architectures: " + str(entry))
        library = path / entry["LibraryIdentifier"] / entry["LibraryPath"]
        validate_archive(library, archs, variant)
        seen.add(variant)


def package():
    metadata = []
    for slice_id in SLICE_IDS:
        directory = OUTPUT / "slices" / ("godot-ios-slice-" + slice_id)
        data = json.loads((directory / "BUILD_INFO.json").read_text(encoding="utf-8"))
        platform, arch = slice_id.split("-", 1)
        if (data["platform"], data["architecture"], data["minimum_ios"]) != (platform, arch, MIN_IOS):
            raise RuntimeError("Slice metadata does not match " + slice_id)
        for variant in VARIANTS:
            name = "libgodot." + variant + ".a"
            if sha256(directory / name) != data["sha256"][name]:
                raise RuntimeError("Archive checksum mismatch: " + str(directory / name))
            validate_archive(directory / name, [arch], platform)
        metadata.append(data)
    expected_source = source_info()
    if expected_source["tracked_changes"] or any(data["source"] != expected_source for data in metadata):
        raise RuntimeError("All slices and the packaging checkout must come from the same clean commit/ref.")
    if len({data["toolchain"]["xcode"] for data in metadata}) != 1:
        raise RuntimeError("All slices must use the same Xcode version.")
    if len({data["toolchain"]["sdk_version"] for data in metadata}) != 1:
        raise RuntimeError("Device and simulator SDK versions must match.")

    bundle = OUTPUT / BUNDLE_NAME
    if bundle.exists():
        shutil.rmtree(bundle)
    bundle.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix="godot-ios-universal-", dir=OUTPUT) as temporary:
        for variant in VARIANTS:
            name = "libgodot." + variant + ".a"
            simulator = Path(temporary) / name
            run(
                "xcrun",
                "lipo",
                "-create",
                OUTPUT / "slices" / "godot-ios-slice-simulator-arm64" / name,
                OUTPUT / "slices" / "godot-ios-slice-simulator-x86_64" / name,
                "-output",
                simulator,
            )
            framework = bundle / ("libgodot.iphone." + variant + ".xcframework")
            run(
                "xcodebuild",
                "-create-xcframework",
                "-library",
                OUTPUT / "slices" / "godot-ios-slice-device-arm64" / name,
                "-library",
                simulator,
                "-output",
                framework,
            )
            validate_xcframework(framework)
            simulator.unlink()
    write_json(bundle / "BUILD_INFO.json", {"source": expected_source, "slices": metadata})
    (bundle / "README.txt").write_text(
        "Godot 3.6.3 iOS static XCFrameworks\n\n"
        "debug = target=release_debug; release = target=release.\n"
        "Both contain iOS arm64 and iOS Simulator arm64/x86_64; minimum iOS 15.0.\n"
        "Static libraries: use Do Not Embed in Xcode. These are engine templates, not a standalone public C API.\n"
        "Replace the corresponding libgodot.iphone.*.xcframework in the Godot iOS export template,\n"
        "or the renamed engine XCFramework in an existing exported project. Preserve the app project and assets.\n"
        "DWARF remains in the archives. Create and retain the FINAL APP .xcarchive and matching app dSYM\n"
        "(DEBUG_INFORMATION_FORMAT=dwarf-with-dsym). A static archive does not have the app's crash UUID.\n"
        "Checks include thin/fat architecture, Mach-O platform, deployment target, DWARF, linker smoke tests\n"
        "and XCFramework Info.plist. Device runtime and app-specific plugins still need app testing.\n",
        encoding="utf-8",
    )
    checksum_lines = [
        sha256(path) + "  " + str(path.relative_to(bundle)) for path in sorted(bundle.rglob("*")) if path.is_file()
    ]
    (bundle / "SHA256SUMS").write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")
    archive = OUTPUT / (BUNDLE_NAME + ".zip")
    archive.unlink(missing_ok=True)
    run("ditto", "-c", "-k", "--keepParent", bundle, archive)
    digest = sha256(archive)
    (OUTPUT / (archive.name + ".sha256")).write_text(digest + "  " + archive.name + "\n", encoding="utf-8")
    print("Packaged %s (sha256 %s)" % (archive, digest))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write(
                "## Godot iOS XCFrameworks\n\n"
                "- Commit: `%s`\n- Xcode: `%s`\n"
                "- Debug and release, iOS 15.0+, device arm64, simulator arm64 + x86_64.\n"
                "- Archive: `%s`\n- SHA-256: `%s`\n"
                "- Unstripped DWARF retained; generate the final app dSYM when archiving in Xcode.\n"
                % (
                    expected_source["commit"],
                    metadata[0]["toolchain"]["xcode"].replace("\n", " / "),
                    archive.name,
                    digest,
                )
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build_parser = commands.add_parser("build", help="Build debug and release for one architecture")
    build_parser.add_argument("platform", choices=("device", "simulator"))
    build_parser.add_argument("arch", choices=("arm64", "x86_64"))
    commands.add_parser("package", help="Package all three validated slices")
    args = parser.parse_args()
    if sys.platform != "darwin":
        parser.error("The build and package commands require macOS with Xcode.")
    if args.command == "build":
        build(args.platform, args.arch)
    else:
        package()


if __name__ == "__main__":
    main()
