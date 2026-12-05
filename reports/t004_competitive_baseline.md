# T004 · Primera entrega local

**Corte objetivo:** 30/09/2025; desembolsos de octubre. Se utilizaron mayo–agosto, los cuatro cortes etiquetados del paquete oficial. El uso de agosto en competencia no certifica que su etiqueta estuviera consolidada el 30/09 en producción. Conservar el embargo para evaluar esa sensibilidad. No se usaron otras fuentes ni se consultó el leaderboard.

| Candidato | Tasa previa al redondeo | Total entero | Media/lote | Entrenamiento | Inferencia/agrupación |
|---|---:|---:|---:|---:|---:|
| [TADQ v6](../submissions/t004_tadq_v6.csv) | 19,065812 % | 13 012 | 650,60 | 65,13 s | 0,20 s |
| [Mediana uniforme](../submissions/t004_median_baseline.csv) | 18,787643 % | 12 822 | 641,10 | No requiere ajuste de modelo | <0,01 s |

Los 20 conteos ordenados y estadísticas de dispersión, SHA-256 de entradas, scripts y CSV, commit base y versiones de dependencias están en el [manifiesto local](../artifacts/t004-v1/manifest.json). El modelo reutiliza el diseño y la penalización de T002: L2 en los coeficientes comunes, interceptos mensuales no penalizados y su mediana al inferir. Los tamaños solo entran al sumar y validar los conteos. Se usa redondeo por mayores restos, conservando el total de la cartera redondeado, con desempate por clave de lote solo en el exportador. La validación independiente usa el lector CSV estándar, cruza el orden de plantilla y calcula los límites desde el mapa.

El CSV es local. El script no usa credenciales y no ofrece ninguna operación de publicación.

Una segunda ejecución desde cero (`artifacts/t004-reproduction/`, 99,06 s de ajuste con carga concurrente) reprodujo ambos CSV byte a byte. Recargar el modelo inicial y volver a inferir v6 también reprodujo exactamente el archivo.
