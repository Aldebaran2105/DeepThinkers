# Estrategia de evaluación manual

## Reglas verificadas localmente

[Bases oficiales](../../BASES-DATATHON/Bases%20oficiales%20Data%20League%202026.pdf), p. 2: «Vie 4 dic · 6:00 pm» para el cierre de envíos. La fecha es 4 de diciembre de 2026. La sede es Lima (p. 1), por lo que la lectura operativa es **18:00 Perú (UTC−05:00)**; la zona no se indica explícitamente junto a la hora. P. 4: **10 envíos diarios por equipo** y el equipo **elige como máximo 3 al cierre**, con código reproducible. A las 19:00 se contrastan con el **70 % privado**. No se documenta selección automática de los tres mejores ni qué sucede al no marcar ninguno. La organización verifica el cumplimiento y define los semifinalistas. La métrica del Reto 3 es MAE de conteos por lote (bases p. 3 y guía de bienvenida p. 13). La plantilla local tiene `ID_LOTE,TOTAL_ESTIMADO`, L01–L20; se usan enteros válidos. La regla genérica de seis decimales para probabilidades no se aplica a estos conteos.

No se envían archivos ni se consulta el ranking desde este programa. El orden se decidió con evidencia histórica y pruebas de estrés, antes de generar el candidato sobre la cartera oficial. Si se evalúa manualmente, no usar feedback público para ajustar tasas, regenerar versiones o cambiar la selección congelada.

1. **Principal:** `DeepThinkers_EBM_RFF_Mediana_Acotada.csv`, 13 524 clientes; corrección macro multifuente acotada y EBM para composición. Mejoró rolling y embargo frente a v7, con un costo medido ante demanda baja. SHA-256 `d766793e89c9ea9816ae61c24a27723933bb2f525d8c97feb0c8a5754bd7ac82`.
2. **Alternativa conservadora:** `DeepThinkers_TADQ_v7_Conservador.csv`, 13 319 clientes; copia idéntica del v7 congelado. Mantiene la guardia, sin la corrección RFF adicional. SHA-256 `9f7718ebe87697138f6caa9208ca84c581f38ecec0335bf79a8d447db22928a3`.

No se recomienda un tercer archivo. JCPOT con cap no mejora el candidato adaptativo y hereda la misma exposición; sin cap es inestable. La mediana directa no conserva robustez ante composición y no se recomienda como apuesta separada. El v6 anterior permanece intacto, fuera de la carpeta nueva.

[Carpeta de carga](../../artifacts/FINAL_COMPETITION_UPLOAD/) · [Selección congelada](../../configs/final_competitive_research/delivery_selection.json) · [Reproducción doble](../../artifacts/final_competitive_research/reproduction.json)
