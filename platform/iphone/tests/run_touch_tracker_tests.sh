#!/usr/bin/env bash
set -euo pipefail

test_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
test_build_dir="$(mktemp -d "${TMPDIR:-/tmp}/godot-ios-touch-tests.XXXXXX")"
trap 'rm -rf "$test_build_dir"' EXIT

"${CXX:-c++}" \
  -std=c++11 -Wall -Wextra -Werror -pedantic \
  "$test_dir/test_iphone_touch_tracker.cpp" \
  -o "$test_build_dir/test_iphone_touch_tracker"

"$test_build_dir/test_iphone_touch_tracker"

if [[ "$(uname -s)" == "Darwin" ]]; then
  xcrun clang++ \
    -std=c++11 -fobjc-arc -Wall -Wextra -Werror -pedantic \
    -framework Foundation \
    "$test_dir/test_iphone_touch_tracker_arc.mm" \
    -o "$test_build_dir/test_iphone_touch_tracker_arc"
  "$test_build_dir/test_iphone_touch_tracker_arc"
else
  printf '%s\n' 'Objective-C++ ARC lifetime checks require macOS; skipped on this host.'
fi
