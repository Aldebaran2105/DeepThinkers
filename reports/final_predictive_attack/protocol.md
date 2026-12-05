# Final Predictive Attack · protocolo y reproducción

Inicio 01:28 Lima, viernes 4 de diciembre. Bases pp. 2–4: 18:00 para cierre (zona Lima inferida por sede), selección manual de hasta tres entregas reproducibles, 70 % privado. No documentan la función que combina entregas del mismo equipo. Recomiendo reservar al menos una hora para selección manual. Sin consulta a Kaggle, sin trabajo empresarial. TabICL/TabPFN siguen sin autorización confirmada; no se usan datos externos ni pesos remotos.

## Entrega experimental congelada

`seg_cap` es el mismo brazo de Maximum Predictive/Breakthrough. Parte de EBM+cap y construye cuatro grupos financieros con soporte potencial (tarjeta cero por pendientes, positiva por intensidad histórica; categoría aparte para dato faltante). Proyecta por mes en momentos RFF condicionados y aplica mediana por fuente, 25 % del delta y cap local ±0,30 pp con guardia. El tope es **relativo al principal**, no a v7. Código, configuraciones y evidencia histórica verificados por hash antes de leer septiembre. Ninguna búsqueda se alimentó de la tasa oficial de este export.

El archivo experimental tiene **13 728 clientes**, 204 más que el principal. Huella `fedcedd8e0ae0889ffbcffff7d4e57d403f0742e4887805992fd67a858381cb4`. Dos entrenamientos con el código congelado entregaron los mismos bytes. Ambos verificaron plantilla, enteros, límites por lote y reversión de filas. La carpeta de carga contiene solo el CSV experimental; no implica reemplazo ni envío. [Lock](../../configs/final_predictive_attack/seg_cap.json) · [Réplicas](../../artifacts/final_predictive_attack/) · [Carga experimental](../../artifacts/FINAL_PREDICTIVE_ATTACK_UPLOAD/).

## Momentos y ELSA

Para cada fuente y ámbito construimos hasta 40 RFF (primeros ocho por vista), dirección de clase `d` y covarianza agrupada intraclase. Usamos esta última como **proxy** de ruido de momentos, no estimamos la covarianza temporal ni la varianza exacta de `m_target−μ0`. GLS con ridge traza y su versión diagonal son controles. Si `A` es definida positiva, la única solución de `min wᵀAw` con `wᵀd=1` es `A⁻¹d/(dᵀA⁻¹d)`. La novedad frente a GLS puro es penalizar las proyecciones de deriva entre centroides de la misma clase y distintos meses autorizados. Para envolvente elipsoidal se añade `λ HᵀH/k`; para peor dirección se añade `λ max_j (H_j w)^2` y se resuelve por pesos duales en simplex. Las filas H se escalan a la energía de la covarianza diagonal; con un único mes, no hay deriva que estimar, y ambas penalizaciones retroceden a diagonal. Mediana por clase es otro control. Comparación global y segmentada, cap común sobre EBM. Si la deriva es paralela a d, ninguna dirección admisible puede cancelarla.

[Controles de identificación](../../experiments/final_predictive_attack/identification.csv): con λ=0,25, la peor dirección reduce el error ante deriva conocida de 26,38 a 15,20 pp, pero aumenta el error ante deriva inédita de 8,56 a 17,17 pp. Todas las direcciones recuperan label shift puro y devuelven idéntico 20 % ante los mundos paralelos con prevalencias reales 15 % y 30 %. La mejora de una envolvente histórica no es garantía de robustez fuera de ella. Ponderar clases de forma diferente exigiría especificar la amplitud por clase ex ante; no se estimó esa amplitud con tres o menos meses por fold.

[Tian, Zhang y Zhao (ICML 2023)](https://proceedings.mlr.press/v202/tian23a.html), ecuaciones 11–12: en binario se usa el instrumento `(2s−1)/(E_s[ω²|X]/π+E_s[ω|X]/(1−π))`, con `ω_y` cociente de priors y `π` fracción de referencia en el conjunto referencia-destino. La ecuación escalar iguala la media objetivo del instrumento y la mezcla ponderada de sus medias condicionadas. Usamos raíz acotada y mínimo de residuo si no hay cambio de signo; la extrapolación se penaliza además en los brazos con cap. Comparadores: BBSE duro, BBSE suave y MLLS. Mismo scorer logístico, referencia de calibración separada del ajuste y corrección de intercepto histórica por fuente/grupo; MLLS no se declara perfectamente calibrado. ELSA multifuente agrega tasas por mediana en vez de combinar instrumentos de distintos priors; el brazo robusto añade shrinkage por dispersión. No se extrapolan las garantías de label shift a deriva condicionada. La combinación confirmada usa la misma media amplitud congelada en Breakthrough, no una configuración nueva elegida de septiembre.

## Portafolio y escenarios

Las 56 ternas de los ocho brazos se comparan en las mismas particiones. El mínimo por partición es **retrospectivo y optimista**, no una regla operativa ni una estimación de posición privada. La sensibilidad a pesos incluye normal, julio, composición y baja demanda; positivo, calidad y embargo se muestran por separado. Las simulaciones de composición reponderan una cartera histórica con reemplazo, sin sintetizar saldos ni cambiar sus etiquetas asociadas, usando intensidades 1,25/1,5/2/3 sobre top 30 % de score v7 y, por separado, uso positivo de tarjeta. Es un cambio de selección/composición, no prueba de que tales carteras se produzcan ni de independencia entre filas remuestreadas. El peso 3 lleva el top 30 % a masa esperada 56,25 %; intensidades menores permiten detectar si la ventaja de v6 solo vive en el extremo.

## Ejecutar desde la raíz

Usar `.venv-tadq/Scripts/python.exe`, `PYTHONPATH=src OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2` en Git Bash. Rutas nuevas en cada réplica; no editar el lock ni volver a congelar sobre el original.

```bash
python scripts/attack_delivery.py --out artifacts/final_predictive_attack/replica-c
python scripts/attack_research.py --out experiments/final_predictive_attack/panel-replica
python scripts/attack_gm_audit.py --out experiments/final_predictive_attack/gm-audit-replica
python scripts/attack_summary.py --panel experiments/final_predictive_attack/panel-replica --gm experiments/final_predictive_attack/gm-audit-replica --out experiments/final_predictive_attack/summary-replica
python -m pytest tests -q
```
