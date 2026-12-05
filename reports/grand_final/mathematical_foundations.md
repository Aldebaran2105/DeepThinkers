# Fundamentos para defensa

Sea `e_l=T̂_l−T_l`, `b=mean(e)` y `u_l=e_l−b`, de suma cero. `MAE=mean|b+u_l|` **no** es aditivo. Triangular: `MAE≥|b|=|Σe_l|/L` solo en lotes evaluados. El experimento a macro común aísla composición; el oráculo usa la tasa verdadera y no es pronóstico ni cota universal. Para los 20 lotes completos, 0,1 pp sobre 68 248 equivale a 3,4124 clientes por lote de error agregado mínimo si ese es el error total; no aplicar a seis lotes públicos.

Clasificación prioriza ranking o pérdidas por fila. Un cambio de intercepto deja AUC constante y cambia el total. Bajo MAE una mediana cuenta menos costo esperado que otras decisiones para la distribución supuesta; la esperanza reconcilia el total de probabilidades y es decisión diferente. No asumir independencia entre lotes si comparten régimen.

DFM resuelve aproximadamente `m=(1−r)µ0+rµ1`. Con referencias fijas, el mínimo cuadrático es la proyección sobre el segmento; la deriva paralela a `µ1−µ0` se confunde con tasa. RFF aproxima el kernel por vectores explícitos de cosenos; por fuente no requiere matrices cuadráticas. La mediana reduce influencia de estimaciones extremas, no sesgos comunes. El cap controla la magnitud, no autentica el signo. EBM agrega efectos univariados y, si se incluyen, interacciones; reconciliar desplaza logits y no convierte efectos en causalidad.

Identificación: mismas X con `P(Y=1|X)=.18` o `.28` impiden distinguir los totales antes de obtener etiquetas o restricciones adicionales. El perfil de Revolution formaliza cómo admitir contaminación puede volver indistinguibles varias tasas. Optimización no elimina esa incertidumbre: hace explícito qué costo se acepta al elegir capacidad.
