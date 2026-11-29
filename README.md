# brujula-datos

Datos de valoración para la app **Brújula de Mercado** (uso personal).

Un proceso automático de GitHub Actions recoge cada día fuentes públicas (FactSet, MSCI, STOXX,
Bundesbank, Banco de la República, ChinaBond/Eastmoney, FRED y Yahoo Finance), calcula la
valoración de acciones, bonos a 10 años y monedas por región, y guarda el resultado en `data/`.
La app lee esos archivos directamente; no contienen claves ni datos personales.
