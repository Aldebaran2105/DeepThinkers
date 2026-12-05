# Final 19 Minutes · 4 dic. 2026

Cinco cortes rolling/embargo congelados, 128 particiones emparejadas, MAE14 entero. Macro de EBM+RFF intacta; referencias financieras ajustadas en historia elegible; se conservan las cuatro familias. Los controles EBM, LightGBM FE, 50/50 y E se recuperan de cachés locales con huellas verificadas.

| Línea | Receta |
|---|---|
| A | EBM con su diseño original más las cuatro familias; configuración histórica, sin refit de RFF. |
| B | FE de 220 rondas por instancia, semillas 1729/2718/31415, aleatoriedad de selección de columnas. Media de probabilidades y una reconciliación posterior. |
| C | CatBoost de profundidad 5, 240 rondas y L2 de 8; interceptos históricos en la función de entrenamiento, suavizados con 5 000 pseudoobservaciones a la tasa fuente agrupada. Sin intercepto de destino. Se compara también una sola mezcla 50/50 CatBoost/E. |

Superar al experimental E en al menos tres cortes, mejorar rolling y meses normales, y no empeorar embargo más de 0,02 MAE14 son condiciones para considerar exportación, no prueba de mejora temporal. Máximo dos recetas experimentales, con duplicación independiente oficial y cotejo SHA-256 antes de abrir carpeta de carga. No consultar plataforma ni alterar siete CSV. Los intervalos de particiones no representan nuevos meses.

**C · CatBoost:** ΔMAE14 frente a E **+0,06399 rolling / +0,05246 embargo / +0,06669 normal**. La mezcla CatBoost/E también pierde **+0,03106 / +0,02176 / +0,03069**. Ambas perdieron en los cinco cortes. Las correlaciones con los errores centrados de E, FE original y EBM abarcan **0,9960–0,9982**. No exportar. [Resultados](../experiments/final19/c/folds.csv).

**A · EBM:** ΔMAE14 frente a E **+0,05692 / +0,02790 / +0,06864** (rolling/embargo/normal); pierde en los cinco cortes. Frente al EBM original **−0,01079 / +0,01228 / −0,02427**: pequeña mejora en rolling/normal, no en embargo, y no desplaza al experimental. No exportar. [Resultados](../experiments/final19/a/folds.csv).

**B · LightGBM FE Bag3:** ΔMAE14 frente a E **+0,01730 / +0,01507 / +0,01646** (rolling/embargo/normal). Mejora al 50/50 anterior, pero pierde frente a E en los cinco cortes; todos los intervalos de sensibilidad a particiones de esa diferencia incluyen cero. No exportar. [Resultados](../experiments/final19/b/folds.csv).

**Cierre 18:45 Lima:** ninguno supera al experimental E. `artifacts/FINAL19_UPLOAD/` queda vacía; no se ejecutó inferencia nueva de septiembre. Los siete CSV anteriores fueron revalidados y pasaron 118 pruebas. Se conserva EBM + RFF acotada como principal y E como experimental. Sin consulta ni envíos a Kaggle; el equipo debe verificar manualmente la prórroga, el cupo de **10 envíos diarios** y las **hasta tres selecciones** antes del cierre.

**Autorización posterior (18:46 Lima):** el equipo solicitó exportar los tres brazos puros como experimentales, sin promoverlos. Se conserva la decisión histórica y se omite su filtro de promoción solo para esta exportación autorizada. Las configuraciones, tasa RFF, datos y semillas están fijados en los locks de `artifacts/final19_reproduction/`.

**Exportación completada (18:49 Lima):** se reprodujo cada archivo dos veces en procesos independientes. Cada par coincidió byte a byte. Los tres resultados tienen 20 lotes válidos, conteos enteros y 13 524 clientes estimados con la tasa RFF original. Son distintos entre sí y de los siete archivos previos, que se revalidaron sin cambios.

| CSV | SHA-256 |
|---|---|
| `DeepThinkers_LightGBM_FE_Bagging_RFF.csv` | `e4a8c3a2da29e9e3d8ca178596088c16f214fc519b071bb1bdb3ab2cbe935e03` |
| `DeepThinkers_EBM_Features_RFF.csv` | `3dff3ebd882c0115147660225914dae077403980892386b224ff66f4c94b0ac7` |
| `DeepThinkers_CatBoost_Features_RFF.csv` | `e6d974ba806dd9ee69f48c43613f0ae18555e6f352b3847d6a225f1f01a8375b` |

Los archivos están en `artifacts/FINAL19_UPLOAD/`. Se abrió en el Explorador `%LOCALAPPDATA%\Temp\opencode\DeepThinkers_FINAL19_UPLOAD_3f9j6ifp` primero con Bagging y luego con los tres archivos solicitados. Sin nuevos experimentos ni envíos.
