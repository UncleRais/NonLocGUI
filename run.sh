#!/usr/bin/env bash
# Compatibility with the original WSL launch command.
exec bash "$(dirname -- "$(realpath -- "${BASH_SOURCE[0]}")")/linux_run.sh" "$@"
