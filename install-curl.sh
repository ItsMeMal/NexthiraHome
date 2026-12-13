#!/usr/bin/env bash
set -Eeuo pipefail

REPOSITORY="https://github.com/ItsMeMal/NexthiraHome.git"
BRANCH="${NEXTHIRA_BRANCH:-main}"

is_termux() {
  [[ -n "${PREFIX:-}" && "$PREFIX" == *"/com.termux/files/usr" ]] && command -v pkg >/dev/null 2>&1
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
    git -C "$source_dir" fetch --depth 1 origin "$BRANCH"
    git -C "$source_dir" checkout -B "$BRANCH" FETCH_HEAD
    git -C "$source_dir" reset --hard FETCH_HEAD
  else
    mkdir -p "$(dirname "$source_dir")"
    echo "Downloading NexthiraHome source..."
    git clone --depth 1 --branch "$BRANCH" "$REPOSITORY" "$source_dir"
  fi
}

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
