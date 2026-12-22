# NonLocGUI

## Руководство пользователя

Для запуска расчёта выберите на вкладке **Расчёт** исполняемый файл NonLocFEM для вашей системы. Открывать проекты и смотреть сохранённые результаты можно без решателя.

Вверху слева отдельно выберите размерность, тип задачи и физику. Настройки постановки находятся слева, сетка и результаты — справа. Язык и оформление меняются через меню **Настройки**.

Кнопка **Проверить постановку** под выбором режима проверяет сетку, материалы, граничные условия и параметры выбранного режима. Зелёная галочка означает, что раздел прошёл проверку. Если используются значения по умолчанию, рядом с названием раздела появляется пометка **(по умолчанию)**. Рядом с красным крестиком указана причина ошибки. Если все разделы прошли проверку, внизу появляется надпись **Постановка готова к расчету**.

Меню **Примеры** открывает каталог готовых постановок со схемами и материалами. Выберите задачу и нажмите **Посчитать**, чтобы загрузить её и сразу запустить расчёт. Результаты сохраняются в настроенной папке расчётов.

- **Задача.** Укажите шаги времени или частоты, начальное распределение, источник и точность сохранения там, где они применимы к выбранному режиму.
- **Сетка.** Задайте сегменты 1D, импортируйте SU2/MSH или нажмите **Добавить фигуру** для построения 2D-области. Выберите круг или прямоугольник и заполните параметры. Внутренний радиус круга задаёт отверстие для кольца. Двойной клик по имени фигуры открывает её настройки. Координаты прямоугольника задают левый нижний угол до поворота, координаты круга задают центр. Положительный угол отсчитывается против часовой стрелки вокруг центра фигуры. Справа можно перетаскивать фигуру и поворачивать за ручку, Shift задаёт шаг 15°. Закрытый замок блокирует изменение положения и размеров. Через **Операции** выберите пересечение, сложение, вычитание или симметрическую разность, два аргумента и имя результата. После успешной операции новая фигура заменяет оба аргумента. **Построить сетку** создаёт элементы в полученной области с учётом отверстий и раздельных частей.
- **Материалы и ГУ.** Назначьте материал для сегмента или области и условие для конца или границы. Материал можно выбрать из встроенной или личной базы. Клик по сетке выбирает группу, выделение рамкой позволяет собрать группу из ячеек или рёбер. Неразмеченные ячейки относятся к `DEFAULT`.
- **Расчёт.** В поле **Выбор запуска** выберите единичный расчёт или серию. Для серии над выбором солвера откроются параметры. Выберите область и перечислите значения через запятую. Для нелокальных вариантов задайте положительный радиус в материале или в параметрах серии. Укажите солвер и папку расчётов, затем нажмите **Рассчитать**. Каждый вариант получает отдельную папку с JSON, журналом и результатами. Прогресс виден в нижней строке окна, журнал открывается справа.
- **Результаты.** Новый запуск показывает свой набор результатов. В 1D кривые серии сравниваются автоматически. В 2D откроется карта поля с цветовой шкалой. Выберите вариант, поле и сохранённый шаг или частоту, настройте палитру и границы шкалы. По двум точкам можно построить 2D-профиль. Настройки графика управляют осями, цветами и стилями линий. Кнопка **Сохранить PNG** экспортирует текущий рисунок.

В формах рядом с физическими величинами указаны единицы. Приглушённая подсказка показывает значение, которое применяется, если поле оставить пустым.

Коэффициент излучения `emissivity` допускает любые конечные неотрицательные значения, в том числе больше 1 для безразмерных расчётов. В излучательном вкладе используется произведение `emissivity` на постоянную Стефана — Больцмана. Для множителя $C$ перед $T^4$ введите $C / \sigma$.

Если независимые фигуры перекрываются, общая часть сетки относится к последней фигуре в списке. Для булева результата используется одно имя области, в том числе если результат состоит из нескольких раздельных частей.

В окне **База материалов** справочные записи доступны для просмотра и назначения. Кнопки **Новый…** и **Создать копию…** добавляют редактируемую запись в личную базу. Личные материалы сохраняются в файле `personal_materials.json` в профиле пользователя.

### Обозначения в формулах

Используйте `x`, `y`, `z` для пространственных координат, `t` для времени и `u` для значения решения. В текущих формах 1D и 2D доступны пространственные аргументы `x` и `x`, `y` соответственно. Допустимые аргументы определяются полем.

Кнопка **Формула…** показывает допустимые аргументы для конкретного поля. Введите `10 + x` для теплопроводности 1D или `293.15 + 10*y` для температуры на границе в 2D. Если поле принимает массив компонентов, введите, например, `["10 + x", 12]`. При записи JSON интерфейс добавляет список аргументов перед двоеточием, например `x : 10 + x`. Солвер связывает аргументы по позиции и вычисляет выражения. Ранее сохранённые формулы сохраняют свои имена аргументов при открытии и повторном сохранении без редактирования.

**Файл → Открыть** читает JSON, связанную сетку и сохранённые результаты из папки `save.folder`. Для расчёта из GUI можно открыть его `config.json` или выбрать **Файл → Открыть папку расчёта** и указать папку расчёта или серии. Если результаты есть, приложение сразу открывает постпроцессор, а сохранённый журнал доступен в разделе **Расчёт**.

При переносе 2D-постановки сохраните относительные пути между JSON, SU2 и файлами результатов. Файл имён групп `*.labels.json` должен оставаться рядом с SU2. При передаче папки серии сохраните общую сетку рядом с папками вариантов.

## User guide

On the **Run** tab, select the NonLocFEM executable for your platform. You can edit projects and inspect saved results without a solver.

Use **Validate project** below the mode selectors to check the mesh, materials, boundary conditions and analysis settings. A green check means the section passed. **(default)** marks sections that use defaults. A red cross appears with the reason for the error. When every section passes, the dialog confirms that the project is ready to solve.

Reference materials are read-only in the **Material library** dialog. Use **New…** or **Create copy…** to save an editable entry in your personal library. Personal entries are stored in `personal_materials.json` in your user profile.

The radiation coefficient `emissivity` accepts any finite nonnegative value, including values above 1 for dimensionless calculations. The radiation term multiplies it by the Stefan–Boltzmann constant. For a coefficient $C$ in front of $T^4$, enter $C / \sigma$.

When independent figures overlap, the last figure in the list owns the shared mesh region. A Boolean result uses one region name, including when it has disconnected parts.

Choose the dimension, analysis type and physics separately at the top left. The left panel holds the project controls. The mesh and results appear on the right. Change the language and theme in **Settings**.

The **Examples** menu opens a catalog of ready-to-run projects with diagrams and materials. Select a project and click **Calculate** to load it and start the solver. Results go to the configured run directory.

- **Setup.** Enter the time or frequency settings, initial distribution, source and output precision available for the selected analysis.
- **Mesh.** Define 1D segments, import SU2/MSH, or click **Add shape** to create a circle or rectangle. An inner circle radius creates an annulus. Double-click a name to edit its properties. Rectangle coordinates give the lower-left corner before rotation, and circle coordinates give its center. Positive angles rotate counterclockwise around the shape center. Drag an unlocked shape to move it and its handle to rotate it, with Shift for 15° steps. A closed lock prevents changes to position and dimensions. **Operations** provides intersection, union, difference and symmetric difference with two operands and a result name. A successful operation replaces both operands with the result. **Generate mesh** meshes the resulting region, including its holes and disconnected parts.
- **Materials and BCs.** Assign materials to regions or segments and conditions to edges or endpoints. Choose materials from the built-in or personal library. Select groups on the mesh or drag a selection box to define one. Unassigned cells belong to `DEFAULT`.
- **Run.** Choose Single or Study under **Run type**. The study form appears above the solver selector. Select a region and enter comma-separated values. For nonlocal variants, set a positive influence radius in the material or study form. Select the solver and output directory, then start the analysis. Each variant gets its own configuration, log and results folder. The log opens on the right and the status bar shows progress.
- **Results.** A new launch shows its own results. A 1D study automatically overlays its curves. A 2D result opens as a map with a color scale. Select the run, field and saved time step or frequency, and set the scale limits and palette. You can also plot a 2D profile between two points. Chart settings control axis limits, colors, labels and line styles. Use **Save PNG** to export the current view.

### Formula notation

Use `x`, `y`, `z` for spatial coordinates, `t` for time and `u` for the solution value. The current 1D and 2D forms take `x` or `x` and `y`, respectively. Each field determines which arguments it accepts.

**Expression…** shows valid examples for the field. Enter `10 + x` for 1D conductivity or `293.15 + 10*y` for a 2D boundary temperature. For a JSON array of components, use a value such as `["10 + x", 12]`. The interface adds the argument list when writing the solver JSON, for example `x : 10 + x`. The solver binds arguments by position and evaluates the expressions. Existing formulas retain their original argument names when opened and saved without edits.

**File → Open** loads the JSON, its mesh and results from `save.folder`. Use **File → Open run folder** to restore a run or study. Keep the mesh, `*.labels.json` and results at their relative paths when moving a project.
