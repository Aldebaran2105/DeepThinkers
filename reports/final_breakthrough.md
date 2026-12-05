# Final Breakthrough · 4 dic. 2026

Inicio 17:16 Lima. Cuatro líneas en paralelo, sin usar septiembre para selección ni tocar congelados. Resultados hasta 17:30; decisión hasta 17:35; reproducción y CSV solo si hay evidencia defendible hasta 17:40; entrega manual desde 17:45. Cierre de bases 18:00 (Lima inferida por sede).

- A: asignación agregada LAD con pseudo-lotes históricos OOT; el lote solo agrupa y evalúa, no se usa como predictor. Conservar el total del principal.
- B: experto condicionado por atributos financieros, aprendido solo de OOT elegible; mismo total y fallback al principal sin historia suficiente.
- C: buscar defectos reproducibles del pipeline congelado, sin modificarlo. Un fallo sintético no implica impacto oficial.
- D: calibración u otro mecanismo distinto, sin reabrir cuantificación o ensambles agotados.

Referencia: MAE14 entero **122,55 rolling / 179,89 embargo / 16,75 normal** en cinco cortes y 128 particiones comunes. Promoción solo con ganancia defendible, no por milésimas ni por julio como único desenlace. 49 huellas y cuatro CSV de 20 lotes verificados; `artifacts/FINAL_BREAKTHROUGH_UPLOAD/` vacía.

**Recuperación:** B/C/D se interrumpieron por cuota del agente; la evaluación local comparte un solo replay EBM de tres ventanas para B (pesos por uso de tarjeta con shrinkage) y D (calibración beta monótona). C verificó nuevamente las cuatro entregas, 49 huellas, transformaciones sintéticas de faltantes/ceros/valores negativos, reconciliación de tasa e invariancia de conteos en el control de inversión de filas. 115 pruebas pasan. No se identificó defecto material en los controles ejecutados; no equivale a una nueva auditoría exhaustiva.

**Límite de la asignación.** A total fijo, MAE20 ≥ |total pronosticado − total observado|/20. El principal ya alcanza esa cota en las 128 particiones de cada protocolo de julio: no hay mejora MAE20 posible a total fijo en ese mes. Eso no impide cambios de MAE14 por el subconjunto de lotes. [Cálculo por corte](../experiments/final_breakthrough/macro_fixed_headroom.csv).

**Resultados operativos · MAE entero de 14 pseudo-lotes, 128 particiones por corte**

| Método | Rolling | Embargo | Normal |
|---|---:|---:|---:|
| EBM + RFF acotada | 122,5525 | 179,8856 | 16,7497 |
| LAD por composición de pseudo-lote | 122,5580 | 179,8856 | 16,7497 |
| Expertos por uso de tarjeta | 122,5632 | 179,8856 | 16,7589 |
| Beta monótona OOT | 122,5612 | 179,8856 | 16,7545 |

LAD solo cambió julio rolling y no mejoró MAE20 en ningún corte. Expertos y beta solo se activaron en julio/agosto rolling; los otros tres cortes conservaron el principal por falta de OOT elegible del mismo protocolo. Ambos perdieron en los dos cortes activos, incluso a macro oracular. [LAD](../experiments/final_breakthrough/a/RESULT.md) · [Tabla por corte](../experiments/final_breakthrough/recovery/folds.csv) · [Manifest de recuperación](../experiments/final_breakthrough/recovery/manifest.json).

**Decisión:** no integrar ni exportar. Mantener EBM + mediana RFF acotada y v6; si el equipo incorpora el segmentado ya reproducido, sustituye a v7. Sin inferencia nueva sobre septiembre ni envíos. Selección manual antes de las 18:00 Lima.
