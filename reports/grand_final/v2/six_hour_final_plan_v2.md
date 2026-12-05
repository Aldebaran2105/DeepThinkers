# Plan presencial 2.0 · 09:00–15:00

Al inicio confirmar qué artefactos, código y datos pueden reutilizarse. La preparación es investigación y ensayo interno: **no hay app preconstruida**. La meta de sede es un flujo local, sin LLM ni nube. CLI más reporte local es la ruta base si una UI agrega riesgo.

| Hora | Trabajo y salida |
|---|---|
| 09:00–09:25 | Coordinación obtiene reglas y rúbrica disponibles. Fijar esquema, métrica, insumos y artefactos permitidos. Si hay etiquetas, separar evaluación y versión antes de observar resultados. |
| 09:25–11:30 | Tres líneas en paralelo con contrato común: ciencia construye inferencia/guardia; decisión implementa escenarios/capacidad con entrada agregada ficticia; QA prepara pruebas locales, datos permitidos, discurso y exportación mínima. |
| 11:30–12:30 | Primer ensamble de punta a punta. Mostrar las tres experiencias con una cartera autorizada o fixture permitido. Si la UI no funciona, abandonar UI, no recortar pruebas. |
| 12:30–13:15 | Validaciones y recorte definitivo. Eliminar primero segmentación, análisis latente, slider interactivo, historial y gráficos secundarios. |
| **13:15–15:00** | **105 minutos protegidos**: 40 integración y prueba cruzada; 25 ensayo con objeciones; 25 regresión, respaldo y entrega; 15 margen. Congelar cambios no críticos. |

## Tres criterios de aceptación

1. **Pronóstico y explicación:** N, total, horizonte, versión, ajuste macro y guardia visibles; misma cartera produce el mismo agregado; entrada inválida rechazada. Ninguna fila en salida.
2. **Incertidumbre y escenarios:** se distinguen sensibilidad de cobertura estadística; se puede cambiar escenario sin reentrenar ni tocar probabilidades de acierto; advertencia cuando falta soporte.
3. **Decisión:** q/costos/presupuesto explícitos; comparar puntual y newsvendor con el mismo pronóstico; capacidad entera dentro del límite, pérdidas con unidades y caso de transición válido. Minimax/flexibles solo si P0 funciona y los insumos autorizan su lectura.

## Contingencias

- Sin datos nuevos: convenio del jurado; usar un caso histórico o ficticio permitido. Nueva X: no simular precisión; nueva Y: medir solo con protocolo autorizado. Otra métrica: agregar evaluador independiente, cambiar política solo si la regla lo exige. Nueva estructura: no inventar columnas; recuperar esquema, o mostrar abstención.
- Segunda laptop: copiar solo fuentes y artefactos autorizados con verificación SHA, preparar instalación offline desde ruedas compatibles, desconectar físicamente la red, correr pruebas y ejemplo, registrar equipo, hora y resultado; repetir con mismo insumo y comparar salida. **No verificado físicamente en segundo equipo.** Si ambos fallan, usar material agregado autorizado y decir que es estático.
