# Revolution 2.0 · evidencia para no reemplazar el principal

## Modelo conjunto y ablaciones

Ajustamos la densidad conjunta `p(x,y,z)=p(y)π[z|y]∏_j N(x_j; μ[y,z,j], σ²[y,z,j])` por EM con etiquetas fuente observadas y estados latentes. Cada clase tiene cuatro componentes diagonales regularizados. Es una factorización equivalente a `p(z)p(y|z)p(x|z,y)` si se define el estado y su soporte, pero los componentes por clase no se interpretan como estados económicos compartidos. El mismo ajuste induce `p(y|x)` por Bayes: no es GMM no supervisado seguido por ajuste ad hoc de etiquetas. Equivale a maximizar log-likelihood conjunta (log densidad marginal + log posterior discriminativa con igual peso), no a añadir una pérdida discriminativa ponderada ni aprender una transición temporal. Usamos cinco variables numéricas preprocesadas, hasta 8 000 filas por ajuste, y covarianza regularizada; la gaussiana no representa exactamente ceros ni faltantes. El destino tiene `r` libre en una grilla, con `p(x|y)` fijo: `ℓ(r)=Σ log[(1−r)f₀(x)+r f₁(x)]`. La independencia temporal no está validada.

| Brazo | Rolling MAE | Embargo MAE |
|---|---:|---:|
| EBM + RFF acotada | 122,80 | 179,63 |
| GMM duro anterior, pooled (referencia, configuración no idéntica) | 145,76 | 170,79 |
| Soft GMM: matching de medias de responsabilidades, micro EBM | 145,33 | 192,31 |
| Conjunto: macro ML y micro Bayes | 233,73 | 445,96 |
| Solo macro conjunta, micro EBM | 233,72 | 445,96 |
| Solo micro conjunta a macro EBM+cap fija | 123,60 | 180,06 |
| Macro conjunta temperada, EBM | 120,55 | 179,65 |

Cambiar solo el micro no corrige el fallo macro: la conjunta estima **32,50 %** en agosto rolling frente a **19,36 %**. La variante temperada mejora rolling en **2,26**, pero empeora el normal de **17,30 a 21,19** y no mejora embargo. Es una señal de regularización, no justifica un CSV. Diez pares de GMM sin etiquetas alineados por asignación húngara sobre coincidencias de responsabilidades en X destino: acuerdo duro **90,08–93,88 %**; L1 suave promedio **0,165**. Incluye variación de submuestra e inicialización; no mide persistencia económica ni estabilidad entre meses.

## Identificación y dependencia del prior

Comparamos histogramas de estado duro, score de responsabilidades, score logístico y log-ratio conjunto. Los tres scores se discretizan por octiles históricos; el perfil soft usa un score construido con responsabilidades, no trata sus fracciones como observaciones categóricas. El contraste continuo anterior es aparte. Referencias fuente individuales, pooled y promedio de fuentes con pooled (partial pooling heurístico). La región numérica usa `deviance−min≤10⁻⁵` por fila, **no** umbral de confianza. Separación L2 y curvatura local son diagnósticas; una curvatura en frontera no se reporta y no se usa para reivindicar información. En pooled, medianas de anchura sin contaminación ~0,5 pp para las cuatro representaciones; al admitir 15 % pasan a **31,0 / 31,0 / 32,5 / 37,5 pp**, respectivamente. En agosto rolling, 18 % y 28 % alcanzan devianza prácticamente nula en las cuatro representaciones. La conjunta no aporta una restricción más informativa en esta auditoría.

Prior Student-t(3) truncado a la grilla, centros ancla o 28 %, escalas 3 o 10 pp y likelihood ponderada por 1, 20 o N filas equivalentes. Con agosto rolling y escala 3 pp, centro ancla: media posterior **19,47 % / 19,99 % / 32,34 %**, frente a media previa **19,44 %**. Cambiar el centro a 28 % da **28,21 %** con 20 filas equivalentes. `n_eff` no es estimado. Con baja potencia predomina el prior; con potencia nominal predomina una densidad mal especificada. No es un modelo jerárquico completo: no se ajustaron hiperpriors, efectos `t` estimados o dinámica con cuatro periodos. El próximo control útil exigiría nueva historia permitida para justificar partial pooling temporal y pesos aprendidos.

## Falsación y literatura

Seis controles algebraicos ejecutados antes del entrenamiento: recuperación en tres tasas bajo shift puro, y misma inferencia cuando X se mantiene y cambia Y. Prueban el núcleo de mezcla/Bayes, no la recuperación del EM en toda familia de densidades. No se ejecutó MFA, representación multivista profunda ni MCMC: las variantes parsimoniosas no justifican esa complejidad aún.

[Saerens et al.](https://doi.org/10.1162/089976602753284446) y [Alexandari et al.](https://proceedings.mlr.press/v119/alexandari20a.html): ajuste de prior por likelihood bajo condicional estable; una solución numérica no valida el supuesto. [Katz-Samuels et al.](https://jmlr.org/papers/v20/17-576.html) motiva distinguir identificación condicionada de mera capacidad de reconstrucción. No trasladamos sus garantías a este dataset. [Tablas: perfiles, estabilidad, priors, resultados y controles](../../../experiments/grand_final/v2/).
