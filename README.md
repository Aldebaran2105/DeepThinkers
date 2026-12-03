<p align="center">
  <img src="imagenes/thumbnail-data-league-400.png" alt="Data League" width="180">
</p>

<h1 align="center">Data League 2026</h1>

<p align="center"><b>Aprende. Demuestra. Conecta.</b></p>

<p align="center">
  Datathon de Ciencia de Datos para estudiantes universitarios y de institutos del Perú.<br>
  <b>Sábado 5 de diciembre de 2026</b> · FIEECS - Universidad Nacional de Ingeniería · Lima
</p>

<p align="center">
  <a href="https://data-league-2026.web.app/"><img src="https://img.shields.io/badge/Web-data--league--2026-0A66C2?style=for-the-badge" alt="Web"></a>
  <a href="https://www.instagram.com/dataleague.pe/"><img src="https://img.shields.io/badge/Instagram-@dataleague.pe-E4405F?style=for-the-badge&logo=instagram&logoColor=white" alt="Instagram"></a>
  <a href="https://www.linkedin.com/company/data-league-hackathon/"><img src="https://img.shields.io/badge/LinkedIn-Data%20League-0A66C2?style=for-the-badge&logo=linkedin&logoColor=white" alt="LinkedIn"></a>
</p>

---

## 🎯 La competencia

Tres retos sobre un **caso real de una entidad financiera**. Cada equipo elige **un solo reto** y se evalúa solo en ese reto.

- **Equipos:** de 2 a 4 integrantes, mayores de 18 años.
- **Premios:** 🥇 S/ 500 · 🥈 S/ 300 · 🥉 S/ 200.

## 🧩 Los tres retos

<table>
  <tr>
    <td align="center" width="33%">
      <a href="https://www.kaggle.com/competitions/data-league-2026-reto-1-anticipa-quien-tomara-un-credito">
        <img src="imagenes/banner-kaggle-reto-1.png" alt="Reto 1">
      </a>
    </td>
    <td align="center" width="33%">
      <a href="https://www.kaggle.com/competitions/data-league-2026-reto-2-perfiles-con-mayor-demanda">
        <img src="imagenes/banner-kaggle-reto-2.png" alt="Reto 2">
      </a>
    </td>
    <td align="center" width="33%">
      <a href="https://www.kaggle.com/competitions/data-league-2026-reto-3-volumen">
        <img src="imagenes/banner-kaggle-reto-3.png" alt="Reto 3">
      </a>
    </td>
  </tr>
</table>

| | Reto | Qué debes predecir | Métrica |
|:-:|---|---|:-:|
| 1️⃣ | **Anticipa quién tomará un crédito** | La probabilidad de que cada cliente tome un crédito el próximo mes. | ROC-AUC · mayor es mejor |
| 2️⃣ | **Identifica los perfiles con mayor demanda** | La proporción de clientes de cada perfil que recibirá crédito. | MAE · menor es mejor |
| 3️⃣ | **Estima el tamaño de la oportunidad** | Cuántos clientes de cada lote recibirán crédito el mes siguiente. | MAE · menor es mejor |

Los enlaces a cada reto en Kaggle, con su métrica y sus reglas:

- 🔗 [Reto 1 · Anticipa quién tomará un crédito](https://www.kaggle.com/competitions/data-league-2026-reto-1-anticipa-quien-tomara-un-credito)
- 🔗 [Reto 2 · Identifica los perfiles con mayor demanda](https://www.kaggle.com/competitions/data-league-2026-reto-2-perfiles-con-mayor-demanda)
- 🔗 [Reto 3 · Estima el tamaño de la oportunidad](https://www.kaggle.com/competitions/data-league-2026-reto-3-volumen)

## 📅 Fechas clave

| Fecha | Hito |
|---|---|
| **Lun 1 de diciembre** | Publicación de bases y enlaces de Kaggle |
| **Vie 4 de diciembre, 6:00 pm** | Cierre de envíos en Kaggle |
| **Vie 4 de diciembre, 7:00 pm** | Anuncio de hasta 30 semifinalistas |
| **Sáb 5 de diciembre** | Semifinal técnica y Gran Final presencial en FIEECS - UNI |

## 📏 Reglas de envío en Kaggle

- Máximo **10 submissions diarios** por equipo.
- Las probabilidades se envían con **6 decimales**.
- Al cierre se eligen como máximo **3 submissions**. Deben tener **código reproducible**.
- A las 7:00 pm del viernes se contrastan con el **70 % privado** del test.
- El ranking de Kaggle es una referencia: la organización define los 10 semifinalistas por reto verificando el cumplimiento de las reglas.

## 🏫 El día presencial (sábado 5 de diciembre)

| Etapa | Horario y formato |
|---|---|
| **Construcción** | 9:00 am – 3:00 pm · laptops propias · mentores por salón · uso libre de internet e IA · cada equipo trabaja solo en su reto |
| **Semifinal técnica** | 3 salas en paralelo (una por reto) · 9 jurados (3 por sala) |
| **Gran Final** | 5 jurados + 1 jurado sorpresa · presentación ejecutiva y preguntas · anuncio de ganadores |

## 🚀 Si recién llegas

1. **Lee las bases oficiales** en [`BASES-DATATHON/`](BASES-DATATHON/).
2. **Revisa las guías** en [`GUIAS/`](GUIAS/).
3. **Descarga los datos** de entrenamiento y prueba desde el enlace de Drive que te compartió la organización, y colócalos en `datos/`. Los CSV grandes no se suben a GitHub.
4. **Entrega tu predicción** con la plantilla de tu reto (abajo).

## 📂 Qué hay en cada carpeta

```
dataleague-2026/
├── 📄 README.md          este archivo
├── 📁 BASES-DATATHON/    bases oficiales del concurso (PDF)
├── 📁 GUIAS/             guías del reto, leaderboard y entregables
├── 📁 datos/             diccionario de variables y plantillas de envío
└── 📁 imagenes/          logo y banners de los retos
```

| Carpeta | Qué encuentras |
|---|---|
| [`BASES-DATATHON/`](BASES-DATATHON/) | Las bases oficiales: premios, fechas, equipos, los tres retos, reglas y el día presencial. |
| [`GUIAS/`](GUIAS/) | Documentación del reto: explicación del caso, leaderboard y cómo se entregan las predicciones. |
| [`datos/`](datos/) | `diccionario.xlsx` (qué significa cada variable) y las plantillas de envío de cada reto. |
| [`imagenes/`](imagenes/) | Logo de Data League y banners de los retos. |

### 📑 Plantillas de envío

- Reto 1: [`datos/plantilla_envio_reto1.csv`](datos/plantilla_envio_reto1.csv)
- Reto 2: [`datos/plantilla_envio_reto2.csv`](datos/plantilla_envio_reto2.csv)
- Reto 3: [`datos/plantilla_envio_reto3.csv`](datos/plantilla_envio_reto3.csv)

---

<p align="center">
  <b>Canales oficiales</b><br>
  🌐 <a href="https://data-league-2026.web.app/">data-league-2026.web.app</a> ·
  📸 <a href="https://www.instagram.com/dataleague.pe/">@dataleague.pe</a> ·
  💼 <a href="https://www.linkedin.com/company/data-league-hackathon/">Data League Hackathon</a>
</p>
