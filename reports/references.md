# Base metodológica

| Trabajo | Alcance en TADQ |
|---|---|
| Bella, Ferri, Hernández-Orallo y Ramírez-Quintana (2010), [Quantification via Probability Estimators](https://doi.org/10.1109/ICDM.2010.75) | PCC y correcciones de cuantificación. PCC implementado como referencia, no garantiza calibración temporal. |
| Saerens, Latinne y Decaestecker (2002), [Adjusting the Outputs of a Classifier to New a Priori Probabilities](https://doi.org/10.1162/089976602753284446) | EM para cambio de priors; candidato, no equivale al ajuste de intercepto a una tasa dada. |
| Lipton, Wang y Smola (2018), [Detecting and Correcting for Label Shift with Black Box Predictors](https://proceedings.mlr.press/v80/lipton18a.html) | BBSE: candidato sujeto a estabilidad condicional y separabilidad. |
| Alexandari, Kundaje y Shrikumar (2020), [Maximum Likelihood with Bias-Corrected Calibration is Hard-to-Beat at Label Shift Adaptation](https://proceedings.mlr.press/v119/alexandari20a.html) | Motivación para comprobar calibración histórica y evitar asumir label shift. |
| Gneiting (2011), [Making and Evaluating Point Forecasts](https://doi.org/10.1198/jasa.2011.r10138) | Mediana bajo pérdida absoluta; no implica que una mezcla temporal concreta esté calibrada. |
| Cawley y Talbot (2010), [On Over-fitting in Model Selection and Subsequent Selection Bias in Performance Evaluation](https://www.jmlr.org/papers/v11/cawley10a.html) | Separar selección y comprobación; limitar grados de libertad. |

**Adaptación del equipo:** ancla de prevalencia + ajuste de intercepto + contracción de composición sobre una partición aleatoria. La identidad de conservación y la cota triangular son matemáticas; la mejora práctica debe medirse. Una mezcla temporal de histogramas o una mediana de escenarios sigue siendo una hipótesis, no una técnica validada en esta cartera.

| Referencia de T007 | Aplicación y alcance |
|---|---|
| Hong (2013), [On computing the distribution function for the Poisson binomial distribution](https://doi.org/10.1016/j.csda.2012.10.006), *Computational Statistics & Data Analysis*, 59, 41–51 | Sumas Bernoulli heterogéneas. Aquí se simulan conteos; la mediana de mezcla usa aproximación normal, no el algoritmo exacto de Hong. |
| Wickramasuriya, Athanasopoulos y Hyndman (2019), [Optimal Forecast Reconciliation for Hierarchical and Grouped Time Series Through Trace Minimization](https://robjhyndman.com/publications/mint/), *JASA* | Coherencia entre agregados. Nuestro ajuste logístico no es MinT ni estima una matriz temporal de covarianzas. |
| Athanasopoulos et al. (2024), [Forecast reconciliation: A review](https://robjhyndman.com/papers/hf_review.pdf), *International Journal of Forecasting* | Distingue pronósticos puntuales reconciliados de distribuciones reconciliadas. |
