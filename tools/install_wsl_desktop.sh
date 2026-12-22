#!/usr/bin/env bash
set -euo pipefail

# Keep the virtual environment path, even if its Python is a symlink.
python_bin=$(realpath -s -- "$(command -v "${1:-python}")")
icon=$("$python_bin" -c 'from nonlocgui.paths import RESOURCES; print(RESOURCES / "assets/nonloc.svg")')
test -f "$icon"
applications="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
install -d -- "$applications"

desktop_value() {
    printf '%s' "${1//\\/\\\\}"
}

desktop_argument() {
    local value=$1
    value=${value//\\/\\\\}
    value=${value//\"/\\\"}
    value=${value//\$/\\\$}
    value=${value//\`/\\\`}
    value=${value//%/%%}
    printf '"%s"' "$(desktop_value "$value")"
}

{
    printf '[Desktop Entry]\nType=Application\nName=NonLocGUI\n'
    printf 'Exec=/usr/bin/env QT_QPA_PLATFORM=wayland %s -m nonlocgui\n' "$(desktop_argument "$python_bin")"
    printf 'Icon=%s\n' "$(desktop_value "$icon")"
    printf 'Terminal=false\nCategories=Science;Engineering;\n'
} > "$applications/nonlocgui.desktop"
printf '%s\n' "$applications/nonlocgui.desktop"
