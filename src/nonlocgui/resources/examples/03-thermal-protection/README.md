# Two-layer thermal protection coating

This example models steady-state heat conduction in a 120 mm wide plate. The outer layer is 0.3 mm of pyrolytic graphite over 10 mm of TZMK-10 quartz insulation. The layers share a row of nodes at the interface, which represents perfect thermal contact.

## Materials

- **Pyrolytic graphite** has a thermal conductivity of $k_x = 300$ W/(m·K) along the coating and $k_y = 3.5$ W/(m·K) through its thickness. The ratio is about 86. [Momentive Technologies material data](https://www.momentivetech.com/products/ceramics/ceramic-coatings/pyrolytic-graphite-coatings)
- **TZMK-10** has a tabulated thermal conductivity of $k = 0.05$ W/(m·K) at 20 °C and 1 bar. The model uses this constant value in both directions. [A. V. Morzhukhina, Moscow Aviation Institute, 2014, Tables 2.1–2.2 (in Russian)](https://mai.ru/upload/iblock/01f/01f6185c7dc5aab3428e42e460d36e27.pdf#page=30)

## Boundary conditions

The outer surface receives a heat flux of $q_{\mathrm{in}}(x) = 1000 + 3500\exp[-2500(x - 0.06)^2]$ W/m², where $x$ is in meters. The same surface emits thermal radiation at a rate of $\varepsilon\sigma T^4$ per unit area with $\varepsilon = 0.8$. This term makes the problem nonlinear. The back surface stays at 293.15 K and the side edges are insulated.

## Mesh and results

The mesh contains 1,472 quadrilaterals, with three rows of elements through the graphite and twenty through the insulation. The outer surface temperature ranges from 413.99 to 426.07 K and peaks at the center of the heated area. Doubling the number of elements in each direction changed the temperature at shared nodes by at most about 0.004 K.
