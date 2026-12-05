# GMNet compacto · mejora fuerte en un régimen, fracaso fuera de él

| Brazo, scorer logístico común | MAE rolling | MAE embargo | MAE normal (junio/agosto rolling) |
|---|---:|---:|---:|
| Mediana histórica | 135,71 | 195,90 | 28,58 |
| Diagonal APP | 247,76 | 234,48 | 322,89 |
| Covarianza completa, multiespacio y CKA | 181,73 | 363,85 | 238,13 |
| Completa + CKA + mezcla de bolsas | **88,30** | 339,57 | 122,68 |

El brazo completo con mezcla recuperó el shock julio rolling (**28,41 %** frente a **28,40 %**; MAE **19,54**), pero en julio embargo estimó **18,44 %** y en agosto embargo **29,23 %** frente a **19,36 %**. En agosto rolling, la tasa fue **25,61 %** y el MAE **213,97**. El rolling agregado mejora gracias a un solo corte, no a una detección de shock replicada. Las bolsas de control del mismo mes mejoran en media de **7,65 a 6,58 pp** (diagonal a completa con mezcla); el nivel de error de control sigue alto, y la aproximación no identifica deriva arbitraria.

El ensayo aumenta fidelidad a GMNet por covarianzas completas (Cholesky), espacios múltiples, CKA y agregación de densidades antes de estimar una tasa. La mezcla por unión de filas se compara a configuración idéntica sin mezcla. No reproduce el tamaño de LeQua, su Bag Mixer ni toda su búsqueda. Covarianza, número de espacios y CKA cambian juntos respecto al control diagonal; su contribución individual no se estima. No se reorientó arquitectura hacia julio. **No promover** por el contraste embargo/normal y por sobreestimación extrema con el mismo scorer logístico. No se incorporó al panel de estrés de portafolio: no pasó el cribado de transferencia. Siguiente experimento razonable requeriría corte etiquetado independiente y repetición multisemilla, no seleccionar por la coincidencia de julio.

[Diseño y reproducción](protocol.md) · [Folds](../../experiments/predictive_breakthrough/gm/folds.csv) · [Controles](../../experiments/predictive_breakthrough/gm/controls.csv).
