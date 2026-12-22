# Sources and third-party notices

The [MIT license](LICENSE) covers original NonLocGUI code. It does not change the terms for third-party components, documentation, data or the external solver. The source distribution does not include a solver executable.

## Project origins

- NonLocGUI started as part of the [NonLocFEM](https://github.com/VIXER13/nonlocal) working tree and its NonLocCFG directory. That tree was based on commit `07a6185576bc9b19e064f701c9402699a266fe95`, with additional local GUI features and fixes. The commit alone does not contain the full interface.
- The solver documentation, theory notes, JSON examples, meshes and reference materials database came from the original project. This copy updates paths and obsolete field names. The original source tree did not specify a project-wide license. The authors retain their rights to these materials. This notice does not relicense them.
- The [thermal protection example](https://github.com/UncleRais/NonLocGUI/blob/main/src/nonlocgui/resources/examples/03-thermal-protection/README.md) lists the sources for the properties of pyrolytic graphite and TZMK-10.

## Dependencies and assets

- [Gmsh](https://gmsh.info/#Licensing) 4.15.2 uses GPL version 2 or later, with an exception for the libraries listed in its license. NonLocGUI uses the Gmsh Python API to generate meshes and read MSH files. If you distribute a bundle containing Gmsh, follow the GPL terms, including the requirements for providing the corresponding source code. The MIT license for the original NonLocGUI code does not waive these requirements. See the [Gmsh source archive](https://gmsh.info/src/).
- [Qt for Python and PySide6](https://doc.qt.io/qtforpython-6/licenses.html) include Qt WebEngine and Shiboken. The licenses of the individual modules and bundled Qt and Chromium components still apply. The distribution includes the texts of [LGPL 3](https://github.com/UncleRais/NonLocGUI/blob/main/src/nonlocgui/resources/assets/licenses/LGPL-3.txt) and [GPL 3](https://github.com/UncleRais/NonLocGUI/blob/main/src/nonlocgui/resources/assets/licenses/GPL-3.txt). See the [Qt license notices](https://doc.qt.io/qt-6/licenses-used-in-qt.html) and [Qt source archives](https://download.qt.io/official_releases/qt/).
- [STIX Two Math](https://github.com/UncleRais/NonLocGUI/blob/main/src/nonlocgui/resources/assets/licenses/STIXTwoMath-OFL.txt) uses the SIL Open Font License 1.1.
- [latex2mathml](https://github.com/UncleRais/NonLocGUI/blob/main/src/nonlocgui/resources/assets/licenses/latex2mathml.txt) uses the MIT license. The help viewer also uses markdown-it-py, mdit-py-plugins, mdurl and Pygments.
- The Windows bundle uses Python and the PyInstaller bootloader. The packaging script copies license notices from the build environment into the `licenses` folder. Before redistributing a build, check the terms of each included library and how you will provide its source code.

NonLocFEM runs as a separate process under its own distribution terms. Selecting its path in the application does not add the executable to this repository.
