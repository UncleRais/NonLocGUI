# Работа с NonLocFEM

[Выбор решателя в окне](start.md#solver) · [Проверка на примере](start.md#example) · [Ошибки запуска](troubleshooting.md)

<a id="cli"></a>

## Путь к решателю из терминала

Для одного сеанса передайте `--solver`. Замените примеры путей своими. Последним аргументом можно указать JSON или папку расчёта. Проект откроется без автоматического запуска.

**Windows, PowerShell**

```powershell
.\windows_run.bat --solver "..\nonlocal\windows-build\NonLocFEM\NonLocFEM.exe"
```

**Linux и WSLg**

```bash
bash linux_run.sh --solver "../nonlocal/build/NonLocFEM/NonLocFEM" "./src/nonlocgui/resources/examples/01-multilayer/config.json"
```

Для нескольких запусков в одном терминале используйте `NONLOCFEM_SOLVER`.

| Терминал | Задать путь | Сбросить |
|---|---|---|
| PowerShell | `$env:NONLOCFEM_SOLVER = "D:\Solvers\NonLocFEM.exe"` | `Remove-Item Env:NONLOCFEM_SOLVER` |
| Bash | `export NONLOCFEM_SOLVER="$HOME/repos/nonlocal/build/NonLocFEM/NonLocFEM"` | `unset NONLOCFEM_SOLVER` |

При старте GUI проверяет по порядку `--solver`, `NONLOCFEM_SOLVER`, сохранённый путь, файл рядом с готовым `NonLocGUI.exe` и каталоги `PATH`. Неверный путь из аргумента или переменной остаётся видимым в поле **Солвер**. Исправьте его или уберите явно заданный путь.

## Файлы запуска

Интерфейс создаёт новую папку с датой и временем для каждого запуска. Одиночный расчёт получает каталог `0001`. В серии каждый вариант хранится отдельно.

```text
run/
├── mesh.su2           # общая сетка 2D
├── mesh.labels.json   # отображаемые имена областей и границ
├── 0001/
│   ├── config.json
│   ├── run.json       # название варианта и признак серии
│   ├── solver.log
│   ├── solution.csv
│   └── solution.vtk   # поле 2D
└── 0002/…
```

Из каталога варианта GUI запускает отдельный процесс `NonLocFEM config.json`. Для 1D сегменты заданы в JSON. В 2D используется `../mesh.su2`. При импорте MSH интерфейс преобразует сетку в SU2.

GUI задаёт `save.folder = "."` и имя результата `solution`. Если переменная `OMP_NUM_THREADS` не задана, GUI задаёт для неё значение `4`. Вывод и ошибки попадают в `solver.log`. Для успешного запуска нужны код возврата 0 и ожидаемые файлы. Ошибки чтения полей отображаются в постпроцессоре.

<a id="fields"></a>

## Результаты

| Режим | 1D | 2D |
|---|---|---|
| Стационарный | `solution.csv` | `solution.vtk` |
| Нестационарный | `0solution.csv`, `1solution.csv`, … | `0_solution.vtk`, `1_solution.vtk`, … |
| Гармонический | `solution_0.csv`, `solution_1.csv`, … | Не поддерживается |

В пользовательских проектах вместо `solution` допустимо имя из `save.csv` или `save.vtk`. CSV содержит заголовок, координату `x` и столбцы полей. Для 2D читается legacy ASCII VTK `UNSTRUCTURED_GRID` с `POINT_DATA`, скалярами, векторами и тензорами. Файлы `run.json` и `*.labels.json` нужны только для восстановления отображаемых имён и серий.

## Совместимость

Параметры постановки описаны в [справке по JSON](https://github.com/UncleRais/NonLocGUI/blob/main/src/nonlocgui/resources/documents/config/config_structure.md) и в меню **Справка → Запуск решателя без GUI → Конфигурация JSON**. Числовой версии протокола нет. Интерфейс не требует от решателя поддержки `--version`. Старые сборки могут отклонять `emissivity > 1`. В механике 1D используется `youngs_modulus`, в 2D — `young_modulus`.

При замене сборки проверьте её [интеграционными тестами](development.md#tests). Они охватывают основные сценарии. Пользовательские законы и параметры стоит проверить отдельно.

<a id="materials"></a>

## Личные материалы

| Система | Путь в профиле пользователя |
|---|---|
| Windows | `%APPDATA%\NonLocFEM\NonLocFEM GUI\personal_materials.json` |
| Linux и WSLg | `~/.local/share/NonLocFEM/NonLocFEM GUI/personal_materials.json` |

Если задан `XDG_DATA_HOME`, он заменяет `~/.local/share`. Эта база общая с прежней версией GUI. Настройки NonLocGUI, в том числе путь к решателю, сохраняются отдельно.
