# NonLocGUI

Графический интерфейс и Python-библиотека для [NonLocFEM](https://github.com/VIXER13/nonlocal). Приложение создаёт постановки, строит сетки Gmsh, запускает единичные и параметрические расчёты и показывает результаты. Поддерживаются теплопроводность и механика в 1D и 2D, стационарная термоупругость в 2D.

Можно открыть сохранённые результаты, подготовить JSON, просмотреть примеры и редактировать геометрию без решателя. Для расчёта нужен готовый исполняемый файл **NonLocFEM** под ту же операционную систему. Исходники C++, NonLocCFG, CMake и компилятор для запуска GUI не нужны.

## Быстрый старт

**[Установка, подключение NonLocFEM и первый расчёт →](docs/start.md)**

| Что у вас есть | Как запустить | Какой файл выбрать в поле «Солвер» |
|---|---|---|
| Готовый ZIP для Windows x64 | Распакуйте целиком и откройте `NonLocGUI.exe` или `windows_run.bat`. Python и WSL не нужны | `NonLocFEM.exe` (уже есть в архиве `with-solver`) |
| Исходники на Windows | Установите Python 3.12 x64 и дважды щёлкните `windows_run.bat`. WSL не нужен | `NonLocFEM.exe` |
| Исходники на Linux или в WSLg | С Python 3.12 запустите `linux_run.sh` через файловый менеджер или командой `./linux_run.sh` | Linux-файл `NonLocFEM` |

В [репозитории NonLocGUI](https://github.com/UncleRais/NonLocGUI) нажмите **Code → Download ZIP** или скачайте исходники через Git.

```bash
git clone https://github.com/UncleRais/NonLocGUI.git
cd NonLocGUI
```

Архив исходников с GitHub содержит скрипты. Готовая сборка для Windows содержит `NonLocGUI.exe` и папку `_internal`. При первом запуске из исходников скрипт ищет подходящее окружение и при необходимости устанавливает зависимости через интернет. На Linux после распаковки ZIP может понадобиться `chmod +x linux_run.sh`. В WSLg по-прежнему работает `./run.sh`.

1. Откройте **Расчёт → Солвер → Обзор…** и выберите **исполняемый файл** NonLocFEM. Приложение запомнит путь.
2. Укажите доступную для записи **Папку расчётов**. Можно оставить предложенную.
3. Откройте **Примеры → 1D Многослойное покрытие → Посчитать**. Вкладка **Результаты** откроется после завершения.

Путь к готовому решателю можно передать на один запуск. В этих примерах проекты лежат рядом.

```powershell
.\windows_run.bat --solver "..\nonlocal\windows-build\NonLocFEM\NonLocFEM.exe"
```

```bash
./linux_run.sh --solver "../nonlocal/build/NonLocFEM/NonLocFEM"
```

[Выбор сборки и способы подключения](docs/start.md#solver) · [Решение проблем](docs/start.md#trouble) · [Формат обмена с решателем](docs/solver.md)

## Работа без окна

Установите библиотеку в окружение командой `python -m pip install .` из корня проекта. Пример выполняет встроенную задачу без окна GUI. Укажите путь к решателю в `NONLOCFEM_SOLVER` или передайте его вторым аргументом `run_solver`. Рабочая копия сохраняется в новой папке, исходная постановка в пакете остаётся неизменной.

```python
from pathlib import Path
from shutil import copytree
from tempfile import mkdtemp

from nonlocgui import frames, load_examples, load_project, read_result, run_solver

example = load_examples()[0]
case = copytree(example.directory, Path(mkdtemp()) / "case")
run = run_solver(case / "config.json", timeout=60)
print(run.stdout)

project = load_project(case)
frame = frames(case, project.config)[-1]
result = read_result(frame.path)
print(case, max(result.fields["temperature"]))
```

Модули расчётных данных можно импортировать без создания `QApplication`. В корне пакета доступны `new_config`, `build_config`, `validate_config`, `build_study`, `Shape`, `generate_mesh`, `load_mesh`, `save_su2` и `MaterialCatalog.default()`. Информация о передаче данных и форматах собрана в [описании интерфейса решателя](docs/solver.md).

## Разработка

Для работы с исходниками установите `python -m pip install -e ".[dev]"` в отдельное окружение. Запустите `python -m pytest -q` и `python -m build`. В `dist` появятся wheel и архив исходников. Тесты, помеченные `solver`, запускают настоящий бинарник, если задана переменная `NONLOCFEM_SOLVER`. Без неё они пропускаются.

В [src/nonlocgui](src/nonlocgui) находятся модули

| Каталог | Назначение |
|---|---|
| `core` | Модель JSON, проверка, проекты, серии и каталог примеров |
| `geometry` | Геометрия, булевы операции, Gmsh, SU2 и MSH |
| `materials` | Справочный каталог и личные материалы |
| `solver` | Поиск внешнего решателя, Python API и очередь Qt |
| `postprocessing` | Чтение CSV и VTK, профили, кривые, карты полей |
| `widgets` | Общие элементы интерфейса, темы, редакторы, справка |
| `resources` | Встроенная документация, сетки, примеры, шрифт и база |

[Панели и формулы](src/nonlocgui/resources/GUI.md) · [Примеры](src/nonlocgui/resources/examples) · [Сборка Windows и проверка релиза](docs/release.md)

## Лицензия

Собственный код NonLocGUI распространяется по [MIT](LICENSE). Условия использования Gmsh, Qt, материалов NonLocFEM и остальных компонентов приведены в [THIRD_PARTY.md](THIRD_PARTY.md).
