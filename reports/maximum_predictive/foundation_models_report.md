# Tabulares preentrenados y TabM local

**TabICLv2: no habilitado para esta ronda.** El [paper de Qu et al.](https://proceedings.mlr.press/v306/qu26a.html) documenta preentrenamiento sintético; el [código de clasificación](https://raw.githubusercontent.com/soda-inria/tabicl/main/LICENSE) y la [ficha oficial de pesos](https://huggingface.co/jingang/TabICL/raw/main/README.md) indican BSD-3-Clause. Esa licencia no concede permiso en el concurso. Las bases locales no especifican autorización de checkpoints externos. No se descargaron pesos ni se ejecutó TabICL v1/v2 o TabPFN. Tampoco se enviaron filas a APIs. No imputar resultados a esas familias.

**Recursos verificados:** RTX 2060 Max-Q 6 144 MiB, driver 616.92 (compatibilidad anunciada CUDA 13.4), RAM 15,42 GiB, PyTorch actual 2.7.1+cpu (`torch.version.cuda=None`, `is_available=False`). No se midió latencia de inferencia TabICL ni se extrapoló rendimiento de H100. Tras permiso explícito, empezar por smoke local offline con contexto 512/2 048 y consulta por bloques, medir RAM/latencia y evitar escalado antes de comprobar AUC y MAE a macro fija. Selección equilibrada por época/clase necesita registrar prevalencia de muestreo y calibrar solo en historia separada.

**TabM local:** [Gorishniy et al.](https://arxiv.org/abs/2410.24210). Implementación oficial `tabm==0.0.3`, `rtdl-num-embeddings==0.0.12` instalados en directorio aislado, sin pesos preentrenados. K=8, 2 bloques de ancho 64, 8 épocas CPU, máximo 80 000 filas históricas, sin tuning de destino. Pérdida BCE por cabeza; promedio de probabilidades y reconciliación a EBM+cap. Pesos de ensemble aprendidos con pares EBM/TabM predichos en meses anteriores fuera de muestra **y disponibles en el corte**, o fallback 0,25 si no hay ninguno. Minimizar varianza centrada o MAE agregado centrado penalizado no equivale a minimizar MAE para el régimen real. [Resultados y tiempos](../../experiments/maximum_predictive/tabm/).

| Scorer con macro EBM+cap | Rolling | Embargo | Oráculo rolling |
|---|---:|---:|---:|
| EBM | 122,804 | 179,634 | 17,743 |
| TabM | 122,851 | 179,551 | 17,856 |
| Ensamble fijo (25 % TabM) | 122,806 | 179,604 | 17,747 |
| Ensamble OOT por varianza | 122,807 | 179,591 | 17,747 |
| Ensamble OOT por MAE de lote centrado | 122,809 | 179,631 | 17,745 |

Tres ajustes distintos y caché en memoria para embargo; tiempos de pared de los folds rolling 65–126 s, incluyendo ajuste EBM, TabM e inferencia/evaluación. Correlación residual 0,9932–0,9958. El ensamble baja levemente varianza residual muestral promedio (0,15409 → 0,15390 para OOT de varianza), no MAE rolling ni oracular. Hay de cero a dos meses OOT elegibles, insuficientes para aprender una ponderación con confianza. No ampliar modelo ni exportar candidato a partir de este contraste.
