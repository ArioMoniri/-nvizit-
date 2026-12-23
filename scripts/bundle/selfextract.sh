#!/bin/sh
# Önvizit @VERSION@ for Linux x86-64: this shell header, then a gzip-compressed tar archive.
#
#   sh onvizit-@VERSION@-linux-x86_64.run [install.sh options]        as root (sudo in front when not root):
#                                                                     extract to a temporary folder and install
#   sh onvizit-@VERSION@-linux-x86_64.run --extract DIR                only extract (inspect, or run install.sh)
#   sh onvizit-@VERSION@-linux-x86_64.run --help                       the installer's options
#
# Check the file first: sha256sum -c onvizit-@VERSION@-linux-x86_64.run.sha256
set -eu
lines=@LINES@
self=$0
case "$self" in /*) ;; *) self=$(pwd)/$self ;; esac

if [ "${1:-}" = "--extract" ]; then
  [ -n "${2:-}" ] || { echo "usage: sh $0 --extract DIR" >&2; exit 2; }
  mkdir -p "$2"
  tail -n +"$lines" "$self" | tar --no-same-owner -xzf - -C "$2"
  echo "extracted to $2/onvizit-@VERSION@ (run its install.sh)"
  exit 0
fi

# /var/tmp, not /tmp: the archive is large and /tmp is often a small memory file system.
work=$(mktemp -d "${TMPDIR:-/var/tmp}/onvizit-bundle.XXXXXX")
trap 'rm -rf "$work"' EXIT INT TERM
# --no-same-owner: the files are the extracting account's, whoever packed them.
tail -n +"$lines" "$self" | tar --no-same-owner -xzf - -C "$work"
set +e
# The installer's --remove-kit deletes this file (and the kit around it) after a healthy run.
ONVIZIT_RUN_FILE=$self
export ONVIZIT_RUN_FILE
"$work/onvizit-@VERSION@/install.sh" "$@"
code=$?
exit "$code"
