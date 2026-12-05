# Feature Heuristics · 4 dic. 2026

## Diseño

Adaptación ligera de [Feature-aware Modulation](https://arxiv.org/abs/2512.03678), no réplica de la arquitectura. Las reglas locales indican ajustar transformaciones solo con historia permitida: los cuantiles, medianas e IQR se calculan **por mes fuente elegible** y se combinan por mediana, usando el mismo mapa congelado para entrenamiento y destino. No se estiman rankings en el destino, ni se añaden fecha, lote, orden o ID. El periodo solo define la referencia histórica y los interceptos FE de entrenamiento. Las variables originales permanecen.

- **A:** LightGBM FE original, reutilizado de la caché verificada; además, EBM y 50/50 como controles.
- **B:** percentiles históricos de saldo, ingreso, uso de tarjeta, frecuencia y avance; percentiles positivos y por perfil de tarjeta con soporte mínimo de 500. Cero observado y faltante conservados como estados distintos; el diccionario no permite declarar todo faltante estructural.
- **C:** distancia logarítmica con signo a la mediana e IQR robusto por perfil con fallback global. Escalas nulas no se extrapolan.
- **D:** saldo capital RCC y uso de tarjeta expresados en meses de ingreso declarado (no cuota/ingreso), amplitud de usuarios de tarjeta entre entidades con deuda, saldo medio por entidad (no concentración HHI) y desembolsos por mes activo dentro de la misma ventana de 60 meses (intensidad relativa, no flujo mensual reconstruido). No se estima utilización sobre límite, no hay límite documentado; no se repiten `SOW_ENT`, ticket promedio o avance de cuotas. El avance se modula únicamente en B/C.
- **E:** unión preespecificada de B/C/D y diferencias de percentil exposición/ingreso y tarjeta/ingreso; no se eligieron columnas viendo las etiquetas de los cortes.

Cada variante se prueba sola y sustituyendo LightGBM FE en el 50/50, sin alterar la macro EBM + mediana RFF acotada. LightGBM mantiene las 220 rondas, los parámetros y el objetivo perfilado. Cinco cortes históricos, 128 pseudo-particiones emparejadas de 14 lotes. La variación entre particiones no mide generalización temporal; cortes de rolling y embargo del mismo mes no son pruebas temporales independientes.

## Factorial

ΔMAE14 entero contra 50/50; negativo es mejor. Los brazos simples reproducen V2 semilla por semilla; no se reajustaron pesos.

| Modificación | Rolling | Embargo | Normal |
|---|---:|---:|---:|
| Pesos adaptativos centrados | −0,00298 | 0 | −0,00446 |
| Redondeo independiente | +0,00167 | −0,00837 | −0,00279 |
| Ambos | −0,00074 | −0,00837 | −0,00642 |
| Interacción (ambos menos suma de efectos) | +0,00056 | 0 | +0,00084 |

Los pesos solo cambian en agosto rolling; en ese corte la interacción es **+0,00167** (ligeramente desfavorable). Los resultados no sustentan una sinergia ni justifican exportar la combinación. [Detalle por corte](../experiments/feature_heuristics/factorial/folds.csv).

En agosto rolling, la combinación ganó **0,01228**, con intervalo Monte Carlo por particiones de **−0,03223 a +0,00768** para el delta. En agosto embargo ganó **0,02232**, pero allí los pesos no cambian: es exclusivamente efecto del redondeo independiente.

## Lectura de las representaciones

**B** mejora diminutamente los tres bloques frente al 50/50, pero no aporta una ganancia clara al comparar con el FE puro que realmente modifica: **+0,00056 rolling / −0,01200 embargo / −0,00028 normal** (ΔMAE14). En cada corte el intervalo Monte Carlo de B contra 50/50 incluye cero, y el reemplazo de FE en el 50/50 empeora rolling y normal. **C** pierde embargo como modelo puro; **D** mejora dos cortes y empeora tres frente al 50/50 como modelo puro. Ninguno de B/C/D mejora rolling y normal al sustituir al FE dentro del ensamble.

La tasa operativa y totales por partición son idénticos por diseño entre los brazos y los controles. Como diagnóstico separado, el **oráculo macro** de D50 gana **0,01172 rolling / 0,00642 embargo / 0,00837 normal**. Ese resultado no es operativo: con RFF congelada, D50 pierde rolling y normal.

| MAE14 entero operativo | Rolling | Embargo | Normal |
|---|---:|---:|---:|
| 50/50 congelado | 122,51507 | 179,88895 | 16,69671 |
| A · FE original | 122,49981 | 179,89927 | 16,67801 |
| B · percentiles | 122,50037 | 179,88728 | 16,67773 |
| C · escala robusta | 122,50707 | 179,90179 | 16,68443 |
| D · relaciones financieras | 122,51804 | 179,88198 | 16,69587 |
| **E · combinación pura** | **122,48475** | **179,86998** | **16,65681** |
| E50 · E mezclado al 50 % con EBM | 122,50837 | 179,87026 | 16,68834 |

**E es el único candidato experimental elegido.** ΔMAE14 contra 50/50: −0,03032 / −0,01897 / −0,03990; contra FE original: −0,01507 / −0,02930 / −0,02121. Gana cuatro cortes contra cada control, con distintos cortes perdidos. Frente al 50/50 gana junio rolling (−0,03292), julio rolling (−0,01116), agosto rolling (−0,04688) y agosto embargo (−0,03850); pierde julio embargo (+0,00056). Los cinco intervalos Monte Carlo por partición contra 50/50 incluyen cero. La selección entre brazos es retrospectiva y no hay mes confirmatorio independiente. E50 no se exporta: reduce el beneficio de E y pierde agosto rolling frente al 50/50 congelado.

Con macro oracular, E también gana los tres promedios frente a 50/50 (−0,05041 / −0,01842 / −0,05246) y frente a FE original. Eso evalúa composición bajo un supuesto no disponible para septiembre, no es evidencia de una mejora de prevalencia.

[Detalle por corte y variación entre particiones](../experiments/feature_heuristics/folds_bcde.csv) · [MAE14 y MAE20 operativo y oracular](../experiments/feature_heuristics/summary_bcde.csv).

## Entrega experimental

18:25 Lima. La réplica histórica de E reprodujo byte a byte las tablas emparejadas y de métricas individuales. Se congelaron la receta, referencias, fallbacks, semillas y macro antes de inferir septiembre. Dos procesos independientes produjeron el mismo [`DeepThinkers_LightGBM_FE_Feature_RFF.csv`](../artifacts/FEATURE_HEURISTICS_UPLOAD/DeepThinkers_LightGBM_FE_Feature_RFF.csv): encabezados oficiales, 20 lotes válidos, 13 524 clientes estimados. SHA-256 `fadfd396a9306d52719357957cfe54124f277d9cac7caca9cefb98198373c4c7`. Los seis CSV previos siguen intactos. Se abrió en el Explorador una carpeta temporal con solo este archivo. No se consultó Kaggle, no hubo envío y no se modifica el principal ni la selección del equipo.
