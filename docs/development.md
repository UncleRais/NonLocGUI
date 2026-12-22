# NonLocGUI для разработчиков

Команды выполняются из корня исходников в активном окружении Python 3.12. Для работы библиотеки не нужны NonLocCFG, CMake и компилятор. Готовый NonLocFEM понадобится для вычислений.

## Расчёт из Python

Установите библиотеку командой `python -m pip install .`. Укажите [путь к решателю](solver.md#cli) в `NONLOCFEM_SOLVER` или передайте его вторым аргументом `run_solver`. Пример копирует постановку во временный каталог, выполняет расчёт и выводит папку с результатами и максимальную температуру.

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

`run_solver(path, solver=None, timeout=None)` запускает решатель в папке JSON с исходными настройками `save`. Папки серии не создаются. Путь из настроек Qt не используется. Журнал доступен в `CompletedProcess.stdout`, при ошибке процесса — в `subprocess.CalledProcessError.stdout`.

Модули данных можно импортировать без создания `QApplication`. Из `nonlocgui` доступны `new_config`, `build_config`, `validate_config`, `build_study`, `Shape`, `generate_mesh`, `load_mesh`, `save_su2` и `MaterialCatalog.default()`.

<a id="tests"></a>

## Тесты и сборка пакета

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
python -m build
```

В `dist` появятся wheel и архив исходников. Для проверки установленного пакета выполните `python -m nonlocgui --version` из другой папки. Команда `python -m nonlocgui` открывает интерфейс.

Без `NONLOCFEM_SOLVER` тесты с реальными расчётами пропускаются. Для проверки новой сборки задайте переменную и выполните `python -m pytest -q -m solver`. Тесты используют временные копии проектов. Три демонстрационные задачи решаются целиком, нестационарные примеры из справки — на двух шагах.

## Структура проекта

Каталоги внутри [src/nonlocgui](https://github.com/UncleRais/NonLocGUI/tree/main/src/nonlocgui) разделены по назначению.

| Каталог | Назначение |
|---|---|
| `core` | Модель JSON, проверка, проекты, серии и каталог примеров |
| `geometry` | Геометрия, булевы операции, Gmsh, SU2 и MSH |
| `materials` | Справочный каталог и личные материалы |
| `solver` | Поиск внешнего решателя, Python API и очередь Qt |
| `postprocessing` | Чтение CSV и VTK, профили, кривые, карты полей |
| `widgets` | Общие элементы интерфейса, темы, редакторы, справка |
| `resources` | Встроенная документация, сетки, примеры, шрифт и база |

[Панели и формулы](https://github.com/UncleRais/NonLocGUI/blob/main/src/nonlocgui/resources/GUI.md) · [Примеры](https://github.com/UncleRais/NonLocGUI/tree/main/src/nonlocgui/resources/examples) · [Протокол обмена](solver.md) · [Сборка Windows](release.md)
