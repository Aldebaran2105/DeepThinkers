# Beyond TADQ v8 · Informe de investigación autónoma

**Decisión: conservar `v7_full`, sin CSV nuevo.** La mejor variante nueva redujo el MAE rolling en **0,034 clientes/lote (0,027 %)** a macro fija. El mejor ajuste de distribución en rolling trasladó parte del error de julio a agosto. Ninguna mejora alcanzó el umbral operativo ni tuvo validación temporal inédita.

## Protocolo y priorización

Se revisaron diccionario, auditorías, checkpoints y selecciones anteriores. El [registro y matriz](autonomous_research_registry.md) cubre H01–H77. Se priorizó (1) probar si las familias ENT/RCC ofrecen una restricción distinta de las mezclas de scores ya ensayadas; (2) separar inestabilidad de la cuantificación de sensibilidad a celdas raras; (3) contrastar una corrección de varianza residual a macro fija; (4) probar dos pronósticos de nivel baratos. La segunda ola se limitó a contaminación coarsened y descomposición analítica; no se escaló a redes, OT ni búsqueda de anclas. Pendiente con mejor relación costo/información: slope micro fuera de tiempo (H55/H61), solo con más calibraciones que una transición de régimen. H40–H43 siguen abiertos para composición con más dominios; no hay evidencia que justifique entrenarlos inmediatamente.

Tres folds rolling y dos con embargo; diez semillas y pseudo-lotes originales. LOMO se reutilizó de v6 como evidencia diagnóstica, no se reejecutó ni se usó para seleccionar. Las features, medianas, transformaciones y fits son históricos. En DFM solo se usan momentos de X objetivo para estimar tasa; los diagnósticos retrospectivos de cohortes y oráculos usan Y objetivo únicamente después de separar predicción de evaluación. Sin ID, lote, orden o fecha como entradas de scorer. No se usó el archivo de prueba ni se consultó Kaggle. Embargo no certifica las latencias reales y todas las evaluaciones reutilizan meses conocidos.

## A–B. Composición, cuantificación y límites de identificación

**Semántica.** `SALDO_CMAC_ENTRE_SALDOTOT` corresponde a cajas municipales, no necesariamente a la entidad; `INGRESO` se declara mensualmente y no es un saldo; `MTOUSO_TARJETA_RCC` no incluye el límite de crédito. Las ventanas de conteos distintos no se restan como flujos. El diccionario no aporta vintages ni denominadores efectivos; se conserva el [inventario v8](../experiments/v8/windows-v1/inventory.csv) con estas precisiones. El cruce predefinido avance por cuotas × existencia de uso de tarjeta dio **+0,045 pp** de composición en julio rolling; el cambio en el residuo de dependencia `h−h_filas h_columnas` fue **0,00268** en media norma L1 por 2 (la mitad de la norma, no una TV entre dos distribuciones de probabilidad). El resultado acota este cruce, no todas las dependencias multivariadas. Las celdas no son clientes enlazados.

**DFM.** Cinco vistas (ENT, RCC, tarjeta, amortización, demografía). Cada una usa momentos lineales robustos o 32 random Fourier features de kernel RBF sobre las variables de esa vista junto con indicadores de faltantes. El pool concatena mapas, no modela interacciones entre todas las vistas. Minimizamos `||m_target−f0−r(f1−f0)||²` con `r∈[0,1]`; el peso es la métrica euclidiana, no GMM eficiente. Comparamos separación con desplazamiento máximo de momentos históricos por clase respecto al pool: es una criba, no validación, y no es evaluable con un solo mes. **Las 12 configuraciones pasan esa criba en julio y agosto rolling**, aunque sus estimaciones van de **18,63–32,57 %** y **21,04–36,71 %** respectivamente. No se seleccionó una vista por su acierto aislado. El RFF conjunto predijo **19,82 % en julio y 22,59 % en agosto** aproximadamente (ver tasas exactas en la tabla por fold); mejora embargo, pero los resultados rolling y la falla de invariancia impiden promoverlo. La vista tarjeta RFF tuvo el menor MAE rolling entre los DFM y aun así perdió frente a v7.

**H76, violaciones que el ajuste no puede detectar.** Escribiendo `d=f1−f0` y `m_target=f0+r d+δ`, el sesgo sin recorte es `dᵀδ/||d||²`. En el control, un shock paralelo da tasa **38 %** para un verdadero **28 %**, con residuo cero; un shock ortogonal aumenta el residuo a **0,10** sin sesgar la tasa. La coincidencia de vistas no elimina un sesgo compartido. Con X fija, `E|p_new(X)−p_old(X)| ≥ |E p_new−E p_old|`; se alcanza para cambios punto a punto de un solo signo (p. ej., escalar `1−p_old` al subir). Esto cuantifica el cambio mínimo bajo la misma ley de X, no el origen del cambio en julio.

**Contaminación.** Para cada histograma se exige `h ≥ (1−ε)[(1−r)f0+r f1]` celda a celda. Esto es exacto para la vista empírica bajo contaminación de mezcla; `r` es la tasa limpia. Con tasa total desconocida en la fracción contaminada, la banda total va de `(1−ε)r_min` a `(1−ε)r_max+ε`. La intersección de restricciones marginales es necesaria, no suficiente para una distribución conjunta. Con celdas finas todas las intersecciones fueron vacías hasta 5 %; algunas estaban dominadas por celdas con conteos casi nulos. **No interpretar 82 % de contaminación empírica como proporción real de clientes alterados.** En el único control de sensibilidad, se fusionaron en la celda modal las celdas con frecuencia histórica <1 % (solo historia, sin ajustar al destino). A 2 % siguen vacías las cinco; a 5 % tres son no vacías. Para julio rolling la banda total da **8,75–27,60 %**; asumir **28 % en la fracción limpia** necesitaría al menos **9,48 %** de contaminación en estas vistas gruesas. No es un intervalo de confianza ni prueba que 28,40 % sea imposible. La lectura útil es el conflicto del modelo y su sensibilidad, no el extremo numérico en celdas raras.

## C–E. Macro, micro y decisiones por lote

| Método | Junio | Julio | Agosto | Rolling | J | Embargo | Oráculo rolling |
|---|---:|---:|---:|---:|---:|---:|---:|
| v6, referencia | 16,99 | 343,99 | 32,95 | 131,31 | 217,31 | 188,47 | 18,00 |
| **v7** | 17,02 | 344,09 | 17,11 | **126,07** | **212,09** | 189,00 | 17,89 |
| RFF, tarjeta | 26,40 | 325,51 | 57,50 | 136,47 | 217,85 | 195,63 | 17,89 |
| RFF, conjunto | 17,17 | 293,93 | 110,47 | 140,53 | 214,01 | 161,66 | 17,89 |
| Estandarizada | 17,02 | 344,09 | 33,47 | 131,53 | 217,55 | 189,00 | 17,89 |
| Winsor 25 % | 17,18 | 349,98 | 23,64 | 130,27 | 217,76 | 195,90 | 17,89 |
| Ridge residual | 17,02 | 344,09 | 17,10 | 126,07 | 212,09 | 189,00 | 17,89 |
| Boosting residual | 16,98 | 344,09 | 17,04 | 126,04 | 212,06 | 189,01 | **17,81** |

**Macro.** Estandarización a la mezcla equi-ponderada de carteras históricas y posterior transporte acotado no superó v7. Winsor fija los cuantiles 25/75 antes del análisis; el resultado no apoya otra búsqueda sobre estimadores de localización. El error de tasa medio rolling es **3,36 pp** en v7, **3,95 pp** en RFF conjunto y **3,95 pp** en RFF tarjeta. La mejora de RFF conjunto en embargo es real dentro del benchmark, pero no identifica un régimen futuro; el deterioro en agosto rolling es de **93,37** clientes/lote.

**Micro.** Ridge minimiza Brier residual centrado dentro de mes, con penalización prefijada y macro v7. El brazo no lineal ajusta residual centrado con 80 árboles pequeños y aplica solo 50 % de corrección; reutiliza la misma logística y mantiene la guardia y tasa. Los residuales de entrenamiento de la base son in-sample, no un stacking OOF. El boosting reduce la varianza oracular en **los cinco folds**; en julio rolling, **0,17584→0,17441**. Sube AUC rolling **0,71487→0,72105**, PR-AUC **0,41244→0,42019** y mejora el oráculo **0,078** rolling y **0,136** embargo, lejos de la señal de **0,5**. Los 21 escenarios emparejados de estrés (7 × 3 cortes, incluyendo shock y mezcla además de calidad) dejan el MAE medio prácticamente igual, **190,508**; peor empeoramiento emparejado del boosting **0,011**. La guardia conservada no pasó a detectar regímenes; no comparar esta media de estrés con el panel anterior solo de calidad. Por costo y ganancia insuficiente no se integró.

**H77, cuánto puede ganar la asignación.** Para errores firmados `e_l` y suma `B`, sea `s=sign(B)` (1 si B=0). La identidad `MAE=|B|/L +2Σ(−s e_l)_+/L` da un techo exacto de mejora a total fijo, no una ganancia alcanzable. Para v7 rolling el exceso es **16,90 / ≈0 / 15,94** clientes/lote. En julio no había espacio para mejorar redistribuyendo el mismo total en las particiones evaluadas. Con residuos fijos sobre una partición aleatoria sin reemplazo se obtiene además `E|E_l|−|E E_l| ≤ sqrt((E E_l)²+Var E_l)−|E E_l|`, por Cauchy–Schwarz. No es una cota universal de Bayes ni estima incertidumbre temporal.

**Decodificador.** Para conteo entero, aumentar `a` en 1 cuesta `2F(a)−1` en MAE esperado; para un total fijo se toman incrementos marginales mínimos en orden no decreciente dentro de cada lote. Bajo regímenes se mezclan CDF, no medianas. Contraejemplo exacto: población uniforme N=100, total 27, lote 2, media 0,54 frente a mediana 0; redondear a 1 añade **0,0618** de pérdida esperada. Esto refuta equivalencia universal entre redondeo y mediana, no justifica reemplazar el decisor v7 para lotes grandes. La ley condicional por tilting ya se comprobó antes. No se simularon pesos de régimen nuevos.

## Reproducción, alcance y referencias

Usar entorno fijado y `PYTHONPATH=src OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2`. Ejemplo desde la raíz, con rutas vacías:

```bash
python scripts/run_autonomous.py --out experiments/autonomous/replica
python scripts/summarize_autonomous.py --run experiments/autonomous/replica --out experiments/autonomous/replica-tablas
python scripts/autonomous_coarsening.py --out experiments/autonomous/replica-coarsening
python -m pytest -q
```

Cinco checkpoints con hashes de entradas y código, versiones y semillas; `--resume` exige el mismo manifiesto. **109,22 s** de ejecución, matrices base **125–251 MB**; no se midió RSS pico ni latencia de producción. Se reprodujo v7 en cada fold a `1e−8`. [Tabla maestra](../experiments/autonomous/experiment_master.csv), [folds y métricas micro](../experiments/autonomous/fold_metrics.csv), [momentos](../experiments/autonomous/moments.csv), [estrés](../experiments/autonomous/stress.csv), [coarsening](../experiments/autonomous/coarsening-v1/contamination_coarsened.csv). La tabla contiene 16 variantes nuevas y dos referencias. Hay 48 pruebas aprobadas; los hashes de los CSV congelados coinciden. Los diagnósticos, regiones y contraejemplos no constituyen prueba competitiva ni nuevos meses.

- [Dussap et al., ECML PKDD 2023](https://arxiv.org/abs/2306.04376): DFM/RFF y robustez bajo restricciones sobre la desviación, no ante cambio arbitrario de `P(Y|X)`.
- [Tachet des Combes et al., NeurIPS 2020](https://arxiv.org/abs/2003.04475): GLS exige invariancia por clase; la representación constante satisface invariancia, pero no identifica tasa.
- [Schumacher et al., JMLR 2025](https://jmlr.org/papers/v26/21-0241.html) y [González et al., DMKD 2024](https://doi.org/10.1007/s10618-024-01014-1): comparativas de cuantificación, no un ranking bajo shocks temporales en este dataset.
- [Rothenhäusler et al., JRSS B 2021](https://doi.org/10.1111/rssb.12398): robustez a intervenciones restringidas, no certificación de mes como ancla. [Gneiting 2011](https://arxiv.org/abs/0912.0902) para pérdida absoluta; [Tang y Tang](https://arxiv.org/abs/1908.10024) para Poisson-binomial.
- Alternativas recientes: [KDEy](https://doi.org/10.1007/s10994-024-06726-5) suaviza densidades; [HistNetQ](https://doi.org/10.1007/s00521-024-10721-1) optimiza bolsas. Ninguno vuelve observables nuevos regímenes solo por cambiar representación o remuestreo.
