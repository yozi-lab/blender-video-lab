#!/bin/sh
# Finder, Linux terminals and the read-only preflight use this same entry point.
set -u
cd -P "$(dirname "$0")" || exit 1
PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:/snap/bin"
export PATH
case "${1:-}" in
  --plan) mode=setup ;;
  "")     mode=start ;;
  *)      echo 'Usage: sh Start.command [--plan]' >&2; exit 2 ;;
esac

python_ready() {
  interpreter=$(command -v python3 || :)
  # On a fresh Mac, the Apple placeholder may launch a developer tools dialog.
  if [ "$interpreter" = /usr/bin/python3 ] && [ "$(uname -s)" = Darwin ] &&
     ! xcode-select -p >/dev/null 2>&1; then
    interpreter=''
  fi
  for candidate in "$interpreter" \
    /Applications/Blender.app/Contents/Resources/5.*/python/bin/python3.* \
    "$HOME"/Applications/Blender.app/Contents/Resources/5.*/python/bin/python3.* \
    /opt/blender/5.*/python/bin/python3.*; do
    [ -x "$candidate" ] || continue
    if "$candidate" -c 'import sys; sys.exit(sys.version_info < (3,9))' 2>/dev/null; then
      interpreter=$candidate
      return 0
    fi
  done
  return 1
}

bootstrap_python() {
  echo 'Blender Video Lab needs Python 3.9+ (standard library only).'
  if [ "$(uname -s)" = Darwin ] && command -v brew >/dev/null 2>&1; then
    set -- brew install python
  elif [ "$(uname -s)" = Linux ] && command -v apt-get >/dev/null 2>&1; then
    set -- sudo apt-get install python3
  else
    echo 'Install Python from https://www.python.org/downloads/ and restart.'
    return 1
  fi
  echo "  + $*"
  [ "$mode" = start ] || return 1
  printf 'Install Python now? [y/N] '
  read -r answer || return 1
  case "$answer" in
    y|Y|yes|YES) "$@" || return 1 ;;
    *) return 1 ;;
  esac
  hash -r
  python_ready || { echo 'Restart your terminal and try again.'; return 1; }
}

main() {
  python_ready || bootstrap_python || return 1
  "$interpreter" -X utf8 -m bvl "$mode"
}

main
result=$?
if [ "$mode" = start ] && [ -t 0 ]; then
  printf '\nPress Enter to close. '
  read -r answer || :
fi
exit "$result"
