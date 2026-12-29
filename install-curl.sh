#!/usr/bin/env bash
set -Eeuo pipefail

REPOSITORY="https://github.com/ItsMeMal/NexthiraHome.git"
BRANCH="${NEXTHIRA_BRANCH:-main}"

is_android_runtime() {
  if [[ -n "${ANDROID_ROOT:-}" || -n "${ANDROID_DATA:-}" || -n "${ANDROID_ART_ROOT:-}" ]]; then
    return 0
  fi
  local getprop_bin sdk
  getprop_bin="$(command -v getprop 2>/dev/null || true)"
  if [[ -x /system/bin/getprop ]]; then getprop_bin="/system/bin/getprop"; fi
  if [[ -n "$getprop_bin" ]]; then
    sdk="$("$getprop_bin" ro.build.version.sdk 2>/dev/null || true)"
    [[ "$sdk" =~ ^[0-9]+$ ]] && return 0
  fi
  return 1
}

resolve_termux_prefix() {
  local candidate pkg_path
  if [[ -n "${PREFIX:-}" && "${PREFIX}" == */com.termux/files/usr && -x "${PREFIX}/bin/pkg" ]]; then
    printf '%s' "$PREFIX"
    return 0
  fi
  pkg_path="$(command -v pkg 2>/dev/null || true)"
  if [[ "$pkg_path" == */com.termux/files/usr/bin/pkg ]]; then
    printf '%s' "${pkg_path%/bin/pkg}"
    return 0
  fi
  for candidate in /data/data/com.termux/files/usr /data/user/0/com.termux/files/usr; do
    if [[ -x "$candidate/bin/pkg" ]]; then
      printf '%s' "$candidate"
      return 0
    fi
  done
  return 1
}

is_termux() {
  local detected_prefix
  detected_prefix="$(resolve_termux_prefix 2>/dev/null || true)"
  [[ -n "$detected_prefix" ]] || return 1
  PREFIX="$detected_prefix"
  export PREFIX
  return 0
}

install_git_termux() {
  if ! command -v git >/dev/null 2>&1; then
    pkg update -y
    pkg install -y git
  fi
}

install_git_linux() {
  if command -v git >/dev/null 2>&1; then
    return
  fi

  if [[ "$(id -u)" -ne 0 ]]; then
    echo "Run the Linux installer with sudo: curl ... | sudo bash"
    exit 1
  fi

  if command -v apt-get >/dev/null 2>&1; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update
    apt-get install -y git
  elif command -v dnf >/dev/null 2>&1; then
    dnf install -y git
  elif command -v pacman >/dev/null 2>&1; then
    pacman -S --needed --noconfirm git
  elif command -v apk >/dev/null 2>&1; then
    apk add --no-cache git
  else
    echo "Cannot install Git: no supported package manager was detected."
    exit 1
  fi
}

prepare_source() {
  local source_dir="$1"
  if [[ -e "$source_dir" && ! -d "$source_dir/.git" ]]; then
    echo "Refusing to replace a non-Git directory: $source_dir"
    exit 1
  fi

  if [[ -d "$source_dir/.git" ]]; then
    echo "Updating existing NexthiraHome source at $source_dir..."
    git -C "$source_dir" pull --ff-only origin "$BRANCH"
  else
    mkdir -p "$(dirname "$source_dir")"
    echo "Downloading NexthiraHome source..."
    git clone --depth 1 --branch "$BRANCH" "$REPOSITORY" "$source_dir"
  fi
}

if is_android_runtime && ! is_termux; then
  echo "Android detected, but a valid Termux package environment was not found."
  echo "Refusing to run the Linux installer on Android. Install/launch Termux and run this installer there."
  exit 1
fi

if is_termux; then
  install_git_termux
  SOURCE_DIR="$HOME/.local/share/nexthira-home/source"
  prepare_source "$SOURCE_DIR"
  exec bash "$SOURCE_DIR/install.sh"
fi

if [[ "$(uname -s)" != "Linux" ]]; then
  echo "Unsupported operating system. Use Android/Termux or a supported Linux distribution."
  exit 1
fi

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Linux installation needs root privileges."
  echo "Use: curl -fsSL https://raw.githubusercontent.com/ItsMeMal/NexthiraHome/main/install-curl.sh | sudo bash"
  exit 1
fi

install_git_linux
SOURCE_DIR="/opt/nexthira-home-source"
prepare_source "$SOURCE_DIR"
exec bash "$SOURCE_DIR/install.sh"
