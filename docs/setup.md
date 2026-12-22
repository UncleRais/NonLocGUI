# Установка NonLocGUI

[Комплект Windows](#portable) · [Исходники](#source) · [Windows](#windows) · [Linux и WSLg](#linux)

<a id="portable"></a>

## Готовый комплект Windows x64

Распакуйте ZIP в отдельную папку, например `C:\Apps\NonLocGUI`. Откройте `NonLocGUI.exe` или `windows_run.bat`. Python и WSL для этой сборки не нужны.

| Архив | Что входит |
|---|---|
| `NonLocGUI-<версия>-windows-x64-with-solver.zip` | Интерфейс и решатель |
| `NonLocGUI-<версия>-windows-x64.zip` | Интерфейс. [Выберите свой решатель](start.md#solver) |

Для переноса скопируйте весь комплект, включая `_internal`. [Результаты](start.md#results) и [личные материалы](solver.md#materials) хранятся отдельно.

<a id="source"></a>

## Исходники с GitHub

На [странице проекта](https://github.com/UncleRais/NonLocGUI) выберите **Code → Download ZIP** и распакуйте архив в доступную для записи папку. Если установлен Git, можно сразу клонировать проект.

```bash
git clone https://github.com/UncleRais/NonLocGUI.git
cd NonLocGUI
```

Запускайте команды из папки с `pyproject.toml`. Скрипты используют Python 3.12 или новее. Для первой установки рекомендуется 3.12. Дождитесь загрузки пакетов, она может занять несколько минут. В дальнейшем с теми же зависимостями можно работать без интернета.

<a id="windows"></a>

## Windows из исходников

Установите [Python 3.12 x64](https://www.python.org/downloads/windows/). При установке выберите Python Launcher (`py`) или добавьте Python в `PATH`. Дважды щёлкните `windows_run.bat`. WSL не требуется.

Для запуска с выводом сообщений откройте PowerShell в папке проекта.

```powershell
.\windows_run.bat --version
.\windows_run.bat
```

<a id="linux"></a>

## Linux и WSLg

Понадобятся Python 3.12 с поддержкой `venv` и графический сеанс. В WSL проверьте [поддержку графических приложений](https://learn.microsoft.com/windows/wsl/tutorials/gui-apps). Папке `C:\repos\NonLocGUI` в WSL соответствует `/mnt/c/repos/NonLocGUI`.

**Ubuntu 24.04.** Установите недостающие [пакеты Python](https://packages.ubuntu.com/noble/python3-venv) и библиотеки.

```bash
sudo apt update
sudo apt install python3.12 python3.12-venv libglu1-mesa libasound2t64 libegl1 libnss3 libxcb-cursor0 libxkbcommon-x11-0
```

**Ubuntu 22.04.** Пакет ALSA называется `libasound2`. Используйте отдельный Python 3.12 с `venv` или существующее окружение `~/.venvs/nonlocfem-gui`. Заменять системный Python не требуется.

Запустите приложение из каталога проекта.

```bash
bash linux_run.sh
```

Для запуска щелчком разрешите выполнение в свойствах файла или выполните `chmod +x linux_run.sh run.sh`. Затем выберите **Запустить как программу**. В терминале также доступны `./linux_run.sh` и прежняя команда `./run.sh`.

<a id="environment"></a>

## Какой Python используется

Скрипт выбирает первый подходящий интерпретатор. Если версии библиотек отличаются от указанных в `pyproject.toml`, он установит их в отдельное окружение проекта.

| Система | Порядок поиска | Куда устанавливаются библиотеки |
|---|---|---|
| Windows | `.venv-win`, `.venv`, активное окружение, `py`, `python` | `.venv-win` |
| Linux и WSLg | `.venv-linux`, `.venv-wsl`, `.venv`, `~/.venvs/nonlocgui`, `~/.venvs/nonlocfem-gui`, активное окружение, `python3.12`, `python3` | `.venv-linux` |

В WSLg скрипт выбирает Wayland, если он доступен и `QT_QPA_PLATFORM` не задан. Чтобы создать ярлык, передайте путь к Python с установленным пакетом `nonlocgui`. Ярлык запомнит полный путь к интерпретатору.

```bash
bash tools/install_wsl_desktop.sh .venv-linux/bin/python
```

[Подключить NonLocFEM и запустить пример](start.md#solver) · [Устранить ошибку](troubleshooting.md)
