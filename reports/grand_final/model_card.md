# Model Card · EBM + mediana RFF acotada

**Uso previsto:** estimación agregada mensual en población del Reto 3, con revisión humana. Versión congelada por `delivery_selection.json`; v7 es alternativa conservadora. Devolver ámbito del forecast y corte de datos. No usar para originación, pricing, aprobación, default, decisión individual, ni captación real. El agregado no elimina riesgos de sesgo.

**Diseño:** v7 ancla; referencias RFF condicionadas por mes; 25 % del desplazamiento, cap ±0,30 pp y guardia; EBM reparte a total común. Explicación: funciones EBM son asociaciones, no efectos; macro se explica por referencias y tope, capacidad por costos y q. Ante esquema inválido rechazar; guardia cero desactiva adaptación/micro. No interpretar calidad como probabilidad.

**Evidencia:** 122,80 rolling / 179,63 embargo frente a v7 126,07 / 189,00; costo en escenario de demanda baja; oráculo exclusivamente diagnóstico. Resultados públicos externos y privados desconocidos. Evaluación de equidad segmentada no ejecutada: sin conclusión de paridad. Encargados: analítica revisa drift/errores y aprueba versión; responsable de datos controla acceso; planificación aprueba supuestos y decisiones; auditoría conserva solo resultados agregados.
