#!/usr/bin/env bash
set -euo pipefail

root=$(dirname -- "$(realpath -- "${BASH_SOURCE[0]}")")
if [[ -n ${WSL_DISTRO_NAME:-} && -n ${WAYLAND_DISPLAY:-} ]]; then
    export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-wayland}"
fi

# Show installation progress and errors when started from a file manager.
if [[ ! -t 1 && -z ${NONLOCGUI_TERMINAL:-} && -z ${WSL_DISTRO_NAME:-} && $# == 0 &&
      -n ${DISPLAY:-}${WAYLAND_DISPLAY:-} ]] && command -v x-terminal-emulator >/dev/null; then
    export NONLOCGUI_TERMINAL=1
    exec x-terminal-emulator -e bash "$root/linux_run.sh" "$@"
fi

launch() {
    local python
    for python in "$root/.venv-linux/bin/python" "$root/.venv-wsl/bin/python" "$root/.venv/bin/python" \
                  "$HOME/.venvs/nonlocgui/bin/python" "$HOME/.venvs/nonlocfem-gui/bin/python" \
                  ${VIRTUAL_ENV:+"${VIRTUAL_ENV}/bin/python"} python3.12 python3; do
        if "$python" -I -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then
            "$python" -I "$root/tools/launch.py" "$@"
            return $?
        fi
    done
    echo "Install Python 3.12 with venv support to run NonLocGUI." >&2
    return 1
}

launch "$@" && exit 0
echo "See $root/docs/start.md for setup and troubleshooting." >&2
if [[ -t 0 && $# == 0 ]]; then
    read -r -p "Press Enter to close..." || true
fi
exit 1
