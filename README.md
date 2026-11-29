# brujula-datos

Datos públicos para el módulo **Valoración** de la app Brújula de Mercado (uso personal).
Un proceso automático de GitHub Actions corre todos los días (5:17 a. m. y 5:43 p. m., hora de Bogotá),
consulta fuentes públicas y deja el resultado en `datos/valoracion.json`, que la app lee.
Aquí solo hay números: no hay claves ni datos personales.

## Qué se calcula por región

| Región | Renta variable (P/U adelantado 12 m) | Bono soberano 10 años | Moneda frente al USD |
|---|---|---|---|
| EE.UU. | S&P 500 — FactSet Earnings Insight (semanal) | Tesoro de EE.UU. | DXY |
| Zona euro | MSCI EMU — ficha mensual MSCI, precio diario de EZU en euros | Bund alemán (Bundesbank) | EUR/USD (BCE) |
| China | MSCI China — ficha mensual MSCI, precio diario de MCHI | China 10A (ChinaBond vía Eastmoney) | USD/CNY (BCE) |
| Emergentes | MSCI EM — ficha mensual MSCI, precio diario de EEM en monedas locales | Promedio ponderado de 10A locales (CNBC) | Canasta de monedas EM (BCE) |
| Colombia | MSCI Colombia (ficha mensual) con precio diario del MSCI COLCAP | TES cero cupón 10A (Banco de la República) | TRM (datos.gov.co) |

- **P/U diario** = precio del día ÷ utilidad esperada implícita en el último dato publicado (entre datos se interpola).
- **Monedas reales**: ajustadas por la inflación relativa frente a EE.UU. (IPC del BIS), expresadas a precios de hoy.
- La historia se reconstruye con informes archivados en el Internet Archive cuando la fuente no guarda historia.

## Archivos
- `datos/valoracion.json` — lo que lee la app (series diarias compactas: `d0`, `dd` = días entre datos, `v` = valores).
- `datos/estado.json` — fecha del último dato bueno y error de cada fuente.
- `datos/crudos/` — datos de cada fuente.
- `scripts/` — el código (`actualizar.py` diario; `--historia` reconstruye 10 años).
