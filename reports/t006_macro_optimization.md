# T006 · Demanda global robusta

Se comparan ubicaciones de tasas, combinaciones y ubicaciones de interceptos en el [benchmark consolidado](../experiments/competitive-summary-v2/experiment_master.csv). Los interceptos de entrenamiento separan nivel mensual de propensión individual. Huber limita influencia a 0,12 logit, y el *pooling* de ubicación agrega el equivalente a dos observaciones en la mediana antes de promediar. Esto no es una posterior ni un modelo estocástico de regímenes. Cuando hay menos de cuatro meses, la media recortada se degrada a media. En particular, con dos meses disponibles no hay una mediana que proteja de un shock: es el punto medio.

## ¿Sirve acercarse a carteras parecidas?

Con el scorer común y cuantiles del predictor lineal, la media de interceptos ponderada por distancia `exp(-d/0,05)` dio **16,99 / 344,01 / 92,23**, contra **16,99 / 343,99 / 32,95** de v6. Moverse solo con los últimos dos interceptos empeoró agosto a **127,45**. Retirar julio de la ubicación, manteniendo la misma propensión, da **33,21** en agosto, sin ventaja frente a 32,95. Retirar mayo o junio de la ubicación da **127,45–127,81**. No se promueve adaptación automática; esto mide solo cambio de ancla, no reestima la pendiente. [Archivo de sensibilidades](../experiments/temporal-sensitivity-v2.csv).

## Decisión ante incertidumbre, no probabilidad del régimen

Sobre una cartera del tamaño oficial se ilustran cambios de −2, 0, +3 y +10 pp respecto de la tasa central, con una aproximación binomial normal a la pérdida del conteo. No hay etiquetas oficiales en ese ejercicio. Con pesos **5/60/10/25 %**, la media de escenarios incurre en MAE aproximado **92,14** en demanda normal contra **18,31** de v6; el minimax **136,50** y el minimax regret **134,68**. El minimax reduce el peor MAE de **341,24 a 204,74**. La decisión de mezcla que minimiza la pérdida ponderada acerca la tasa de 19,07 a aproximadamente 19,52 %, a costa de elevar el MAE normal a **22,32**. Cambiar pesos cambia la decisión; no se infirieron esos pesos de cuatro meses. [Tabla de escenarios](../experiments/macro-scenarios-t006-v1.csv).

No se promueve un cuantificador de histogramas sin una hipótesis identificable nueva: T002 y T003 ya muestran que la tasa puede cambiar con X fija. El barrido de ±0,1 a ±10 pp se conserva separado, centrado en el oráculo histórico y, por tanto, no desplegable. No se generó una cuadrícula de envíos.

**Mejor ubicación nueva:** Huber obtiene **16,99 / 343,99 / 17,39**, media **126,12** y J **212,12**. La mejora de 5,19 en media proviene enteramente de agosto. En junio y julio coincide con la mediana de interceptos (uno o dos meses); embargo tampoco incluye tres meses para validarla. Se conserva como hipótesis, no como finalista. El pooling da 130,74 de media; la media, última tasa y recencia sufren con el arrastre de julio. Sin una validación que diferencie Huber de la mediana en más de un mes, no hay base para promoverla.
