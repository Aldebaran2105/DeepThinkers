# High-Risk Predictive Challenger

## Alcance

Inicio 02:00 del viernes 4 de diciembre, hora Lima. Cierre 18:00 según bases (p. 2; zona inferida por sede), selección manual de hasta tres reproducibles (p. 4). Se volvió a leer el PDF: el permiso de internet e IA figura para la jornada presencial, no confirma checkpoints externos en la clasificatoria. No se descargaron ni ejecutaron TabICLv2/TabPFN; no se enviaron datos a servicios externos. RTX 2060 Max-Q de 6 GiB detectada, pero el entorno PyTorch 2.7.1 local es CPU (`torch.version.cuda=None`). No se cambió el entorno. Sin Kaggle ni septiembre.

## Prueba controlada

Encoder MLP pequeño de 12 dimensiones, mismo inicializador y secuencia de minibatches para BCE y BCE + 0,15 de pérdida contrastiva. Minibatches balanceados mes×clase. Positivos: misma clase, otro mes. Negativos: otra clase, cualquier mes. El resto no participa en el denominador. Temperatura 0,15. La fecha solo determina dominios/presupuesto de muestreo, no entra como predictor. Con un mes no existen positivos temporales: ambos brazos son el mismo BCE en junio rolling y julio embargo; solo **tres** folds aportan comparación contrastiva real.

Tres semillas fijas, 500 pasos por ajuste; 25 % de cada mes×clase reservado antes de aprender diseño y encoder. Prototipos de dos clases por mes y ajuste del intercepto del scorer balanceado se calculan exclusivamente sobre esa reserva. La media destino de embeddings normalizados se proyecta sobre cada segmento entre prototipos y se toma mediana. Contrastes: PCC calibrado por intercepto, prototipos directos, corrección 25 % acotada ±0,30 pp **respecto de la macro archivada de EBM+cap** (no respecto de v7), y macro EBM+cap fija para aislar composición. El principal no se reentrenó ni se mezcló con la red: se reutilizan sus tasas y métricas archivadas.

| Método | Rolling | Embargo | Normal | Oráculo rolling |
|---|---:|---:|---:|---:|
| EBM + RFF acotada | 122,80 | 179,63 | **17,30** | **17,74** |
| BCE a macro fija | 122,94 | 179,66 | 17,50 | 17,97 |
| Contrastivo a macro fija | 122,94 | 179,67 | 17,50 | 17,97 |
| PCC contrastivo | 129,30 | 186,15 | 23,48 | 17,97 |
| Prototipos BCE | 148,46 | 166,02 | 102,56 | 17,97 |
| Prototipos contrastivos | 143,82 | **165,55** | 95,99 | 17,97 |
| Prototipos BCE con cap | 121,40 | 171,56 | 20,34 | 17,97 |
| Prototipos contrastivos con cap | **121,40** | 171,56 | 20,33 | 17,97 |

Entre folds activos, la distancia promedio fuente–destino dentro de clase cae ~77 %, **pero la separación de clases cae ~76 %** (0,521→0,126). En unidades de separación, la deriva baja solo 7,6 % (0,0565→0,0522). Las etiquetas destino solo calculan este diagnóstico. La dispersión media de la tasa de prototipos entre semillas sube de 0,37 a 0,47 pp (cinco folds); reducir distancias no equivale a aumentar estabilidad. El contraste reduce el error de prototipos directos frente a BCE, pero no recupera una macro usable. En julio rolling sus tasas por semilla son 20,85–21,81 % frente a 28,40 % real; en agosto rolling 22,41–23,65 % frente a 19,36 %.

**Resultado decisivo:** los dos caps dan la misma macro en cada fold y semilla (diferencia máxima menor que 10⁻¹²). El beneficio de embargo no distingue al contraste de BCE; ambos empeoran los meses normales en ~3,03 MAE vs principal. A macro fija tampoco hay ganancia. En 128 particiones de 14 pseudo-lotes por fold/semilla, el contrastivo a macro fija queda en 16,87 MAE14 normal frente a 16,88 de BCE; con cap, 19,60. Son mediciones retrospectivas de particiones emparejadas, no validación independiente ni probabilidades privadas.

**Decisión:** no congelar ni exportar un quinto CSV y no abrir carpeta de carga. Se verificó el lock anterior y la huella del segmentado. Los cuatro CSV se conservan intactos. No se realizó envío alguno. No extrapolar este resultado a todas las arquitecturas contrastivas.

## Reproducción local

`PYTHONPATH=src OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2 .venv-tadq/Scripts/python.exe scripts/high_risk_challenger.py --out experiments/high_risk_challenger_replica`

[Tabla maestra](../../experiments/high_risk_challenger/master.csv) · [120 evaluaciones por fold/semilla](../../experiments/high_risk_challenger/fold_metrics.csv) · [Deriva y separación](../../experiments/high_risk_challenger/prototype_drift.csv) · [Simulación 14](../../experiments/high_risk_challenger/sim14.csv) · [Manifiesto](../../experiments/high_risk_challenger/manifest.json).
