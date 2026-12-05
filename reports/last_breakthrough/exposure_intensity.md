# Ajuste por duración: restricción nueva, sin ganancia estable

`src/tadq/research/v8.py:fit_intensity` ya ajustaba cloglog con interceptos libres por mes; `scripts/run_v8.py` transportaba esos interceptos sin días explícitos. Con interceptos libres, incluir `log(D_t)` en el ajuste **no cambia la máxima verosimilitud**: reparametriza `α_t=β_t+log(D_t)`. La restricción nueva es de transporte: usar `β_t=α_t−log(D_t)` y reconstruir en objetivo `β_t+log(D_obj)` con coeficiente 1. La tasa histórica se transporta como `1−(1−r_t)^(D_obj/D_t)` bajo intensidad acumulada proporcional a días; para una población heterogénea es una aproximación de tasa representativa, no identidad para el promedio. No usar variables calendario aprendidas, festivos ni exposición individual no observada. El número de días deriva de la definición de mes siguiente, no de una fuente predictiva externa. Septiembre implicaría octubre (31 días), sin leer la cartera.

| Modelo | Rolling | Embargo | Normal |
|---|---:|---:|---:|
| Principal archivado | 122,80 | 179,63 | 17,30 |
| Logística v7 | 126,07 | 189,00 | 17,06 |
| Cloglog sin exposición | 126,76 | 190,62 | 17,27 |
| Cloglog con offset | 126,15 | 185,86 | 20,76 |
| Mediana diaria sin modelo cloglog | 134,74 | 190,98 | 31,79 |
| Mediana diaria segmentada por tarjeta | 132,24 | 191,17 | 28,32 |

Offset vs cloglog sin exposición: junio **17,11→21,41**, julio **345,74→336,93**, agosto **17,42→20,10**. En agosto embargo empeora **35,67→43,80**; todo el beneficio de embargo viene de julio. Desviación muestral de interceptos con dos fuentes (julio rolling o agosto embargo) sube de **0,0032 a 0,0264** al expresarlos por día; con tres fuentes en agosto rolling baja apenas de 0,314 a 0,305. Bajo shocks sintéticos emparejados la media de MAE aumenta de 160,88 a 166,67 en baja demanda y disminuye de 305,09 a 299,30 en demanda alta. No demuestra estabilidad diaria. [Offsets](../../experiments/last_breakthrough/exposure_offsets.csv) · [Estrés](../../experiments/last_breakthrough/stress.csv).
