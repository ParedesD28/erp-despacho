# Fase 2 — Diseño para revisión del abogado

Este papel es una **propuesta**. No cambia el programa que ya está en internet. No borra datos. No se programa nada de lo que aquí se describe hasta que usted lo corrija y diga que sí.

La fase 1 (fechas, términos del panel, reloj en blanco, quitar la purga de acuerdos) queda en su propia rama y no se mezcla con este diseño.

Palabras que se usan abajo:

| Palabra | Qué significa aquí |
| :--- | :--- |
| Tipo de proceso | La clase de caso: ejecutivo de administración, pagaré, tutela, etc. |
| Etapa | El escalón en el que va el caso (demanda, notificación, sentencia…). El caso no retrocede de escalón. |
| Plazo | El tiempo para hacer algo. |
| Día hábil judicial | No cuenta sábado, domingo, festivo, Semana Santa ni el receso del 20 de diciembre al 10 de enero. Tampoco un día en que ese juzgado esté cerrado por un acuerdo. |
| Día calendario | Cuenta todos los días, como el almanaque. Si el vencimiento cae en día no hábil, pasa al siguiente hábil. Así cuenta la ley los plazos de meses y de años. |
| Calidad | De qué lado está el despacho en ese expediente: demandante, demandado, accionante, deudor, etc. |
| Pelota | Quién debe actuar ahora, ya cruzado con la calidad: el **Abogado** (nos toca), el **Juzgado**, o la **Contraparte** (el término es de ellos; solo se vigila). |
| A VALIDAR | No estoy seguro del punto de derecho o de la costumbre del despacho. No se carga al programa hasta que usted lo confirme. |
| Propuesta pendiente | Respuesta ya dada por usted, anotada aquí, que todavía no queda cerrada hasta que la confirme. |
| Aditivo | Solo se agregan cuadros o columnas. No se borra lo que ya existe. |

Hoy el programa solo deja dos “naturalezas”: **EJECUTIVO** o **VERBAL**, y una sola escalera de 9 escalones para todos. Los plazos (subsanar 5 días, excepciones 10, liquidar 10, etc.) son los mismos para todos. Este diseño propone un tipo propio, con su escalera y sus plazos, editables después sin tocar código.

---

## 1. Los siete tipos

| Código interno | Nombre en pantalla | Para qué sirve | Norma de cabecera |
| :--- | :--- | :--- | :--- |
| `EJECUTIVO_PH` | Ejecutivo de propiedad horizontal | Cobro de cuotas de administración | CGP (proceso ejecutivo). Certificado de deuda: Ley 675 de 2001, art. 48. Propuesta pendiente |
| `EJECUTIVO_SINGULAR` | Ejecutivo singular | Pagaré, letra de cambio y, si usted lo confirma, factura | CGP arts. 422 y siguientes; Código de Comercio para el título |
| `MONITORIO` | Monitorio | Cobro de una deuda de dinero, de contrato, ya exigible y de mínima cuantía | CGP arts. 419 y 421 |
| `RESTITUCION` | Restitución de inmueble arrendado | Que devuelvan el inmueble arrendado | CGP art. 384 (es un verbal con reglas propias) |
| `INSOLVENCIA_PNNC` | Insolvencia de persona natural no comerciante | Negociar deudas o liquidar el patrimonio de quien no es comerciante | CGP, título de insolvencia. El art. 531 describe el fin. Los demás números: **A VALIDAR 8** |
| `TUTELA` | Acción de tutela | Tutela, impugnación y desacato | Constitución art. 86 y Decreto 2591 de 1991 |
| `VERBAL` | Verbal civil o comercial | El verbal ordinario que no es restitución ni monitorio | CGP, proceso verbal |

Los plazos de **días** se cuentan en días hábiles judiciales. Los años del desistimiento tácito (art. 317 núm. 2) van en tiempo de almanaque. La tutela, en la propuesta pendiente, también usa días hábiles para el fallo y la impugnación.

Usted podrá, más adelante, cambiar el número de días o el nombre de una etapa en una pantalla de administración. Lo de este papel es el **catálogo inicial**.

Cada plazo dice de qué **lado** es el término (demandante, demandado o juzgado). La pantalla no lo pinta fijo: lo cruza con la calidad. Por eso existe un tercer dueño, **Contraparte**, además de Abogado y Juzgado. El punto que antes pedía confirmar ese tercer dueño queda resuelto en el diseño.

---

## 2. Calidad: de qué lado actúa el despacho

Todo proceso guarda la **calidad**. Sin ella no se radica uno nuevo. No es un comentario: cambia el reloj, la cartera y a quién se le puede escribir.

### 2.1 Valores según el tipo

| Tipo | Calidades que se pueden elegir |
| :--- | :--- |
| Ejecutivo de PH, ejecutivo singular, monitorio, restitución, verbal | Apoderado del **demandante / ejecutante**, o apoderado del **demandado / ejecutado** |
| Tutela | **Accionante**, **accionado** o **vinculado** |
| Insolvencia de persona natural no comerciante | **Deudor** o **acreedor** |
| Cualquier tipo, si más adelante se acepta | **Tercero** o **llamado en garantía**. **A VALIDAR 9** |

“Nuestro cliente” es la persona (o el conjunto) a quien representamos en esa calidad. La otra parte es la contraparte. Los dos quedan guardados en el expediente.

### 2.2 Cómo la calidad mueve el reloj

Cada plazo del catálogo trae un **lado legal**: a quién le corre el término (demandante, demandado o juzgado). La calidad lo convierte en uno de tres dueños:

| Lado legal del plazo | Si esa es nuestra calidad | Si es el otro lado |
| :--- | :--- | :--- |
| Demandante / ejecutante / accionante / acreedor | **Abogado** — nos toca | **Contraparte** — solo se vigila |
| Demandado / ejecutado / accionado / vinculado / deudor | **Abogado** — nos toca | **Contraparte** — solo se vigila |
| Juzgado | **Juzgado** | **Juzgado** |

Ejemplos:

| Plazo | Somos demandante o ejecutante | Somos demandado o ejecutado |
| :--- | :--- | :--- |
| Subsanar la demanda (art. 90, 5 días) | Abogado. Nos toca | No corre para nosotros |
| Notificar el mandamiento (30 días de la firma) y cautelares (15 días) | Abogado. Nos toca | Contraparte. Solo se vigila |
| Excepciones (art. 442, 10 días) o contestación | Contraparte. El término es de ellos | Abogado. Nos toca contestar |
| Liquidar el crédito (art. 446) | Abogado, si a nosotros nos encargan presentarla | Contraparte, si la presenta el ejecutante y nosotros solo objetamos. Quien objeta, cuando el auto se lo da, pasa a Abogado |
| Fallo, mandamiento, audiencias | Juzgado | Juzgado |

En tutela: la impugnación de 3 días nos toca si nos conviene impugnar (seamos accionante o accionado). Si el término es de la otra parte, se ve como Contraparte. El vinculado se trata como defensa: no es cobro. **A VALIDAR 10** solo si a veces el vinculado es, en realidad, un acreedor al que sí hay que cobrar.

En insolvencia: si somos el deudor, los plazos de la solicitud y del acuerdo nos tocan. Si somos acreedor, vigilamos los de él y nos tocan los nuestros (presentarnos, objetar el crédito).

Si el tipo no trae plazo, o la calidad está vacía en un expediente viejo todavía no revisado, sigue la regla de la fase 1: **Abogado**, con el aviso “Término no determinado”. No se deja la casilla en blanco.

### 2.3 Alertas según el lado: riesgo u oportunidad

El mismo artículo no se escribe igual si el peligro es nuestro o si podemos pedirlo.

| Aviso | Si nos toca a nosotros | Si le toca a la contraparte |
| :--- | :--- | :--- |
| Art. 317 núm. 1 (lo requirieron) | **Riesgo.** Si no cumplimos, pueden declarar desistida nuestra actuación y poner costas | **Oportunidad.** Si ellos no cumplen, podemos pedir el desistimiento |
| Art. 317 núm. 2 (el expediente está quieto) | **Riesgo.** Hay que impulsar antes del año o de los dos años | **Oportunidad.** Podemos pedir la terminación si a ellos les tocaba moverlo |
| Art. 90, último inciso (30 días para que a usted le notifiquen el mandamiento o el admisorio) | **Riesgo del demandante.** Si somos ejecutantes y el juzgado no notifica, el año del art. 121 puede correr desde la demanda | Si somos demandados, no es nuestra carga. No sale como tarea |
| Art. 121 (un año del juzgado para sentenciar; seis meses en segunda) | **Oportunidad de pedir** cuando la demora nos perjudica | Si la demora nos favorece, el aviso es solo informativo, sin tarea. **A VALIDAR 13** |

Los avisos del 538 (chequeo de la insolvencia), del 90 y del 121 quedan **prendidos** en esta propuesta.

### 2.4 Cartera y cobro: candado

Si defendemos al deudor, ese proceso **no es cartera por cobrar**.

Quedan **fuera** de estos sitios:

| Sitio | Qué pasa si la calidad es de defensa |
| :--- | :--- |
| Totales de cartera del panel y cualquier tablero armado con el liquidador | No suma |
| Cartas de cobro | No se ofrece el proceso |
| CRM de cobro | No sale como gestión de cobro |
| Campañas de SMS | No entra |
| Campañas y chats de cobro por WhatsApp | No entra |

Calidades de **defensa** (fuera de cobro): demandado, ejecutado, accionado, vinculado, deudor de la insolvencia, y el tercero o llamado en garantía si al final se acepta esa calidad.

Calidades de **cobro** (siguen en cartera): demandante, ejecutante, accionante, acreedor de la insolvencia.

Candado duro, además del filtro del proceso: **a nuestro cliente no se le escribe como si fuera el deudor.**

Antes de enviar un SMS, un WhatsApp o una carta, el programa compara el destinatario con el cliente de ese expediente. Si es el mismo, **bloquea el envío** y muestra “Este número es de un cliente nuestro. No se envía cobro.” No basta con esconder el proceso de una lista: el envío también se niega.

Ese candado cubre el expediente donde lo defendemos. Si la misma persona es cliente en un caso de defensa y deudor en otro de cobro, hace falta su decisión. **A VALIDAR 11.**

Un prejurídico en el que asesoremos al deudor, antes de que exista juzgado, también queda fuera de cartera y de mensajes. Propuesta: sí. **A VALIDAR 12.**

### 2.5 Ficha, informes y filtro

| Dónde | Qué se ve |
| :--- | :--- |
| Ficha del expediente | “Nuestro cliente” y “Contraparte”, con la calidad en letras (“Apoderado del ejecutado”, “Accionante”, “Deudor”…) |
| Lista de expedientes | Columna Calidad, y un filtro (cobro, defensa, tutela, insolvencia, o la calidad exacta) |
| Informes | La misma separación. Un informe de cartera no mezcla los de defensa |
| Panel | Los contadores de cartera y de cobro ignoran la defensa |

### 2.6 Procesos que ya existen

Todos los de hoy son cobros de administración o de acreedores. La propuesta de migración les pone calidad **demandante / ejecutante**.

No queda escondido: salen en la misma lista de revisión del tipo, con la frase “calidad propuesta: apoderado del demandante o ejecutante, porque el expediente actual es de cobro”. Usted puede cambiar una fila antes de aplicar. Si no la toca, ese es el valor que se guarda, con el motivo escrito.

---

## 3. Escalera y plazos de cada tipo

En las tablas, “Lado” es a quién le corre el término por ley. La pelota de la pantalla sale de la sección 2. “Base” es el artículo. Lo marcado como propuesta pendiente está en la sección 13 y todavía puede corregirse.

### 3.1 Ejecutivo de propiedad horizontal y ejecutivo singular

La escalera es la misma. Cambia el papel que se cobra y la calculadora (la de cuotas, que ya existe, o la nueva de títulos). No se toca la calculadora de cuotas. El certificado de deuda se cita por la Ley 675, art. 48 (propuesta pendiente).

| Orden | Etapa | Plazo | Lado | Base |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Presentación de la demanda | Ninguno (ya se radicó) | Juzgado | CGP, demanda ejecutiva |
| 2 | Inadmisión | 5 días hábiles para subsanar | Demandante | CGP art. 90 |
| 3 | Mandamiento de pago | El juzgado no tiene un día fijo para librarlo | Juzgado | CGP, ejecutivo |
| 4 | Que al demandante le notifiquen el mandamiento | 30 días hábiles desde la radicación. Alerta prendida | Demandante (riesgo suyo) | CGP art. 90, último inciso. Propuesta pendiente |
| 5 | Medidas cautelares | 15 días hábiles. Se conservan como plazo de la firma | Demandante | Costumbre del programa, no un artículo único. Propuesta pendiente |
| 6 | Notificación del mandamiento al deudor | 30 días hábiles. Se conservan como plazo de la firma | Demandante | Si el juez requiere, entra además el art. 317 núm. 1. Propuesta pendiente |
| 7 | Excepciones de mérito | 10 días hábiles desde la notificación | Demandado | CGP art. 442. Si los representamos, nos toca. Si representamos al ejecutante, es Contraparte |
| 8 | Traslado y decisión (seguir adelante o sentencia) | Sin día fijo. El art. 121 (un año) queda como alerta | Juzgado | CGP, ejecutivo y art. 121. Propuesta pendiente |
| 9 | Liquidación del crédito | 10 días hábiles | Quien deba presentarla u objetarla | CGP art. 446 (ya está así en el programa) |
| 10 | Terminación | Ninguno | Juzgado | Pago, acuerdo o archivo |

### 3.2 Monitorio

| Orden | Etapa | Plazo | Lado | Base |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Demanda | Solo cabe si la deuda es de dinero, viene de un contrato, está determinada, ya se puede cobrar y es de **mínima cuantía** | Demandante | CGP art. 419. Mínima cuantía = 40 salarios mínimos, guardados por año. Propuesta pendiente |
| 2 | Requerimiento de pago | 10 días hábiles para pagar o explicar por qué no debe, con pruebas | Demandado | CGP art. 421. Propuesta pendiente |
| 3 | Si paga | El proceso termina | Juzgado | CGP art. 421 |
| 4 | Si no dice nada | Sentencia sin recursos y sigue la ejecución | Juzgado | CGP art. 421 |
| 5 | Si se opone | El asunto pasa a verbal sumario. El demandante tiene 5 días hábiles para pedir más pruebas | Demandante | CGP art. 421 |
| 6 | Audiencia | La del verbal sumario | Juzgado | CGP art. 392, citado por el art. 421 |

### 3.3 Restitución de inmueble arrendado

| Orden | Etapa | Plazo | Lado | Base |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Demanda, con el contrato o prueba sumaria | Ninguno al radicar | Demandante | CGP art. 384 núm. 1 |
| 2 | Inadmisión | 5 días hábiles para subsanar | Demandante | CGP art. 90 |
| 3 | Admisión y notificación | La dirección del arrendatario es el inmueble, salvo pacto distinto | Juzgado | CGP art. 384 núm. 2 |
| 4 | Traslado para oponerse | 20 días hábiles. Si es de mínima cuantía y el juez lo lleva como verbal sumario, 10 días hábiles. Si no se opone, el juez ordena la restitución | Demandado | CGP art. 384 núm. 3, con el traslado del art. 369 o, en sumario, del art. 391. Propuesta pendiente |
| 5 | Falta de pago | El demandado no es oído hasta consignar lo que la demanda dice que debe, o mostrar los recibos de los 3 últimos períodos | Demandado | CGP art. 384 núm. 4 |
| 6 | Cánones que se causan durante el proceso | Aviso **cada mes**. Hay que consignarlos en ambas instancias. Si no, deja de ser oído | Demandado | CGP art. 384 núm. 4. Propuesta pendiente |
| 7 | Mejoras | Solo si las alega al contestar; se tratan como excepción | Demandado | CGP art. 384 núm. 4 |
| 8 | Sentencia y entrega | Sin día fijo en esta propuesta | Juzgado | CGP art. 384 |

### 3.4 Insolvencia de persona natural no comerciante

Esto **no es** la insolvencia de sociedades (Ley 1116). Si la persona controla sociedades, esa ley es la otra. El art. 532 lo dice.

Muchos trámites de negociación ocurren en un **centro de conciliación o en una notaría**, no en un juzgado. El reloj “Juzgado” solo aplica cuando el expediente ya está en un despacho judicial (sobre todo la liquidación del patrimonio).

| Orden | Etapa | Plazo que se propone cargar | Lado | Base |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Solicitud (negociar, convalidar un acuerdo privado, o liquidar) | Ninguno | Quien pide (deudor o acreedor, según la calidad) | CGP art. 531 |
| 2 | Chequeo de cesación de pagos | Lista, no es un reloj: dos o más deudas con dos o más acreedores, con más de 90 días, **o** dos o más ejecutivos; y que eso sea al menos la mitad del pasivo. Alerta **prendida** | Quien presenta la solicitud | CGP art. 538. Propuesta pendiente |
| 3 | Reparto: conciliación, notaría o juzgado | Sin número de días en este papel | Según el trámite | El art. 535 **ya no** es el de admisión: hoy habla de gratuidad. Los días de la audiencia: **A VALIDAR 2** |
| 4 | Audiencia de negociación | No se inventa un día | Conciliador o notario | **A VALIDAR 2** |
| 5 | Acuerdo de pago, o fracaso | Los días del acuerdo son los que el acta diga | Quien deba cumplir lo suyo | **A VALIDAR 2** |
| 6 | Liquidación patrimonial (ya judicial) | Sin cifra fija en este papel | Juzgado | **A VALIDAR 2** |
| 7 | Terminación | Ninguno | Juzgado o el centro, según el trámite | — |

Hasta que usted confirme los días, este tipo **no dispara plazos automáticos**. Solo guarda la etapa y muestra “término no determinado”, como ya hace la fase 1.

### 3.5 Tutela, impugnación y desacato

La propuesta pendiente cuenta el **fallo en 10 días hábiles** y la **impugnación en 3 días hábiles**. El desacato no inventa un número: se copia del auto. Presentar la tutela sigue pudiendo hacerse cualquier día (Decreto 2591 art. 1). Si los 2 días, los 20 días y las 48 horas también son hábiles, es **A VALIDAR 3**.

| Orden | Etapa | Plazo | Lado | Base |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Presentación | Se puede presentar cualquier día | Accionante | Decreto 2591 art. 1 |
| 2 | Corrección, si el juez no entiende el hecho | 3 días hábiles, en la misma propuesta del fallo | Accionante | Decreto 2591 art. 17 |
| 3 | Fallo de primera instancia | 10 días hábiles desde la presentación | Juzgado | Decreto 2591 art. 29. Propuesta pendiente |
| 4 | Notificación del fallo | Al día siguiente de proferido | Juzgado | Decreto 2591 art. 30 |
| 5 | Impugnación | 3 días hábiles desde la notificación | Quien impugne (nos toca si somos nosotros) | Decreto 2591 art. 31. Propuesta pendiente |
| 6 | Envío al superior | 2 días desde la impugnación bien presentada | Juzgado | Decreto 2591 art. 32. **A VALIDAR 3** |
| 7 | Fallo de segunda | 20 días desde que el superior recibe el expediente | Juzgado | Decreto 2591 art. 32. **A VALIDAR 3** |
| 8 | Envío a la Corte Constitucional | 10 días desde que queda en firme la segunda instancia; si no hubo impugnación, al día siguiente del fallo | Juzgado | Decreto 2591 arts. 31 y 32 |
| 9 | Cumplimiento de una tutela concedida | El juez pone el plazo, y no puede pasar de 48 horas | Quien deba cumplir | Decreto 2591 arts. 27 y 29 núm. 5. **A VALIDAR 3** |
| 10 | Incidente de desacato | El plazo se copia del auto. No se inventa un “3 días” | Quien señale el auto | Decreto 2591 arts. 27 y 52. Propuesta pendiente |

La sanción de desacato (arresto hasta 6 meses y multa hasta 20 salarios mínimos) va en consulta al superior cuando se impone. Eso se anota como etapa “Consulta del desacato”, sin un día que la ley no da.

### 3.6 Verbal civil o comercial

| Orden | Etapa | Plazo | Lado | Base |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Demanda | Ninguno al radicar | Demandante | CGP, proceso verbal |
| 2 | Inadmisión | 5 días hábiles | Demandante | CGP art. 90 |
| 3 | Admisión | Sin día fijo | Juzgado | CGP |
| 4 | Contestación | 20 días hábiles (art. 369). Si es de mínima cuantía y va como verbal sumario, 10 días hábiles (art. 391) | Demandado | La misma propuesta de la restitución |
| 5 | Excepciones previas | Van en reposición contra el auto admisorio, en el sumario | Demandado | CGP art. 391, solo si es sumario |
| 6 | Audiencia inicial | Sin día fijo | Juzgado | CGP art. 372 |
| 7 | Audiencia de instrucción y juzgamiento | Sin día fijo | Juzgado | CGP art. 373 |
| 8 | Sentencia | Sin día fijo de la firma. Alerta del art. 121 prendida: un año desde la notificación del admisorio, y 6 meses en segunda | Juzgado | CGP art. 121. Propuesta pendiente |
| 9 | Recursos | Reposición o apelación: 3 días hábiles | Quien recurra | CGP arts. 318 y 322 (ya están en el programa) |
| 10 | Terminación | Ninguno | Juzgado | — |

---

## 4. Cómo pasan los procesos que ya existen

No se borra la columna vieja (`naturaleza` sigue siendo EJECUTIVO o VERBAL). Se agrega una columna nueva, vacía al principio: el tipo de esta fase 2.

Antes de escribir nada, el programa muestra una **lista de revisión**: expediente, lo que dice hoy, el tipo que propone y el motivo. Usted puede corregir fila por fila. Solo después pulsa “Aplicar los que están claros”.

| Lo que ya está guardado | Tipo que se propone | ¿Se aplica solo? |
| :--- | :--- | :--- |
| Ejecutivo y la obligación principal es cuotas de administración (o el saldo sale de expensas del apartamento) | Ejecutivo de PH | Sí, y queda anotado el motivo |
| Ejecutivo y la obligación principal es pagaré o letra, sin cuotas de administración | Ejecutivo singular | Sí |
| Ejecutivo y la obligación es factura | Ejecutivo singular, con la marca “revisar si es título” | No, hasta que usted confirme. **A VALIDAR 7** |
| Ejecutivo y la obligación es “otra”, sin cuotas | Ejecutivo singular, con marca de revisión | No |
| Ejecutivo con las dos señales (cuotas y además pagaré o letra) | Ninguno | No. Lista de conflictos. **A VALIDAR 6** |
| Verbal | Ninguno | No. Puede ser restitución, verbal civil u otra cosa. **A VALIDAR 5** |
| Cartera prejurídica (todavía no hay juzgado) | Ninguno | No. Sigue en cobro. Cuando se demande, usted elige el tipo |

La regla es explícita y se puede volver a leer: cada fila guardará el motivo (“obligación principal = cuotas de administración”). Lo dudoso no se adivina.

La **calidad** de todos los que ya existen se propone como apoderado del demandante o ejecutante, en esa misma lista, porque hoy son cobros. El detalle está en la sección 2.6.

---

## 5. Reloj

### 5.1 Calendario de suspensiones

Hoy el reloj ya salta sábados, domingos, festivos, Semana Santa y el 20 de diciembre al 10 de enero. Eso se queda.

Se agrega un calendario de **cierres extra**:

| Alcance | Ejemplo | Efecto |
| :--- | :--- | :--- |
| Todo el país | Acuerdo del Consejo Superior de la Judicatura | Esos días no cuentan en ningún plazo de días hábiles |
| Un juzgado | Cierre por calamidad o paro de esa sede | Solo los procesos de ese juzgado |

Cada cierre tiene: fecha inicial, fecha final, motivo, quién lo escribió y un enlace o número del acuerdo. Se puede borrar de la lista activa sin perder el historial (queda anulado, no desaparece).

Los cierres extra sí paran los plazos de días hábiles, incluidos el fallo y la impugnación de tutela de la propuesta pendiente. Los años del art. 317 núm. 2 no se pausan día por día: se cuentan en almanaque y, si el vencimiento cae en día no hábil, pasan al hábil siguiente (art. 118).

Riesgo: el juzgado hoy es un texto libre (“Juzgado 1” y “Juzgado Primero…” no son el mismo texto para la máquina). La suspensión de un juzgado solo aplica cuando el nombre coincide, ignorando mayúsculas. El resto solo recibe las suspensiones nacionales. Arreglar los nombres es un trabajo aparte.

### 5.2 Desistimiento tácito (art. 317)

Son dos relojes distintos. Los dos se ven en el expediente.

**Número 1 — le exigieron una carga.** El juez ordena cumplir algo en 30 días (subsanar, notificar, integrar el contradictorio, etc.). Si no se cumple, puede declarar desistida esa actuación y condenar en costas.

| Pieza | Propuesta |
| :--- | :--- |
| Cuándo empieza | El día siguiente a la notificación del requerimiento |
| Cuánto | 30 días |
| Qué días | Hábiles judiciales (art. 118). Propuesta pendiente |
| Pelota | Abogado si el requerimiento es nuestro (riesgo). Contraparte si es de ellos (oportunidad de pedirlo). Sección 2.3 |
| Qué lo corta | Cumplir la carga. En el programa, el plazo se corta cuando usted marca “carga cumplida”. No adivina si un memorial sirvió. Propuesta pendiente |

**Número 2 — el expediente está quieto.** Sin requerimiento previo.

| Pieza | Propuesta |
| :--- | :--- |
| Cuándo empieza | El día siguiente a la última notificación, diligencia o actuación |
| Cuánto | 1 año. Si ya hay sentencia en firme a favor del demandante, u orden de seguir adelante la ejecución: 2 años |
| Qué tiempo | De almanaque (art. 118: vence el mismo día del año siguiente; si no existe ese día, el último del mes; si cae inhábil, el hábil siguiente) |
| Qué lo corta | Cualquier actuación que usted registre reinicia el año, salvo que la marque “no impulsa”. Propuesta pendiente |
| No cuenta | El tiempo en que las partes suspendieron el proceso de común acuerdo (art. 317, literal a) |
| Aviso | Amarillo a los 9 meses (o a los 21 si el plazo es de 2 años) y rojo el último mes |

Hay casos en los que el artículo no se aplica. La lista legal no se copia aquí completa. **A VALIDAR 1.**

El aviso dice “riesgo” o “oportunidad” según la sección 2.3. No es siempre una tarea nuestra.

### 5.3 Plazos según el tipo y la calidad

El reloj deja de usar la lista única para todos. Lee el plazo del tipo y lo cruza con la calidad (sección 2). Si no hay plazo, o el expediente sigue en la lista de revisión, sigue la regla de la fase 1: **Abogado**, con el aviso “Término no determinado”. No se deja la casilla en blanco.

---

## 6. Calculadora de títulos valores

Al lado de la calculadora de cuotas de administración, que **no se modifica**.

Sirve para pagaré, letra y, si usted lo incluye, factura. No lee las cuotas del apartamento ni crea cuotas nuevas.

| Dato que usted escribe | Para qué |
| :--- | :--- |
| Capital | La suma del título |
| Fecha de exigibilidad | Desde cuándo corre el interés |
| Tasa pactada | Efectiva anual. Propuesta pendiente |
| Tope | La usura certificada del período, que el programa ya guarda. No puede cobrar por encima. Cuál certificado (comercial, consumo u otro): **A VALIDAR 4** |
| Abonos | Fecha y valor de cada pago |
| Fecha de corte | Hasta qué día liquida |

Orden del abono, si el deudor no dijo a qué deuda lo aplicaba (Código Civil art. 1653, la misma idea que ya usa la bolsa de las cuotas): primero intereses, después capital. Si hay varios capitales, el más viejo primero. Si el deudor sí indicó la imputación, se respeta la que usted escriba.

| Decisión | Propuesta pendiente |
| :--- | :--- |
| Interés sobre interés | No. Solo interés sobre el capital que sigue debiendo |
| Tasa | Efectiva anual, con tope de usura |
| Honorarios | Ninguno en esta fase |

Esta calculadora no se abre para un proceso en el que defendemos al deudor. El candado de la sección 2.4 también la cubre.

La pantalla muestra, abono por abono, cuánto se fue a intereses y cuánto a capital, y el saldo. Se puede bajar a PDF o Excel, igual que la otra calculadora, en un paso posterior. Esta fase deja el cálculo y la vista.

---

## 7. Unidades (apartamentos) activas o inactivas

Hoy un proceso se puede inactivar, con motivo e historial. Un apartamento **sin proceso** no. Hace falta porque hay unidades que ya no se cobran y no tienen expediente.

No se borra el apartamento. Se marca.

| Dato | Regla |
| :--- | :--- |
| Estado | Activo o inactivo. Los que ya existen quedan **activos** |
| Para inactivar | Motivo obligatorio (al menos una frase), fecha y usuario |
| Para activar de nuevo | También queda en el historial, con usuario y fecha |
| Historial | No se edita ni se borra |
| Listas | Por defecto se ven las activas. Hay un filtro “ver inactivas” |
| Proceso vivo | Si el apartamento tiene un proceso activo, el programa **avisa** y no apaga el proceso solo. **A VALIDAR 8** |
| Cobro y SMS | Una unidad inactiva no sale en campañas nuevas. Lo ya enviado no se toca |

---

## 8. Varios correos y teléfonos por persona

Hoy cada contacto tiene un solo correo y un solo teléfono. Esos campos **se quedan**, para no romper lo que ya lee el programa. Además se abre una lista.

| Dato de cada correo o teléfono | Regla |
| :--- | :--- |
| Valor | El número o el correo |
| Principal | Uno solo de teléfono y uno solo de correo. El resto son adicionales |
| Fuente | Por ejemplo DataCrédito, el deudor, un juzgado, o “ya estaba en el programa” |
| Fecha de reporte | Cuándo se conoció |
| Veces reportado | Cuántas veces apareció esa fuente. Sube cuando usted (o luego una carga) lo vuelve a registrar |

Lo que hoy está en el contacto se copia como **principal**, fuente “ya estaba en el programa”, sin inventar una fecha de DataCrédito.

SMS y WhatsApp usan el teléfono principal. Propuesta pendiente.

En esta fase no hay conexión automática con DataCrédito. Solo se anota lo que alguien escriba (fuente, fecha, veces). Propuesta pendiente.

El candado de la sección 2.4 usa esos teléfonos y correos: si el número principal es el de nuestro cliente en un proceso de defensa, el cobro no sale.

---

## 9. Qué se agrega en la base (sin borrar nada)

Nombres técnicos, para quien programe. En pantalla usted no ve estos nombres.

| Qué | Tipo de cambio | Para qué |
| :--- | :--- | :--- |
| `tipos_tramite` | Cuadro nuevo | Los siete tipos |
| `tipos_tramite_etapa` | Cuadro nuevo | Escalera de cada tipo, con el orden |
| `tipos_tramite_plazo` | Cuadro nuevo | Días, tipo de día, lado legal (demandante, demandado o juzgado) y artículo |
| `procesos.tipo_tramite_id` | Columna nueva, vacía al inicio | El tipo de cada expediente |
| `procesos.tipo_tramite_motivo` | Columna nueva | Por qué se clasificó así |
| `procesos.calidad` | Columna nueva | Demandante, demandado, accionante, accionado, vinculado, deudor, acreedor. Tercero solo si se acepta |
| `procesos.cliente_contacto_id` | Columna nueva | Nuestro cliente en ese expediente. El candado de cobro lo usa |
| `suspensiones_terminos` | Cuadro nuevo | Cierres nacionales o de un juzgado |
| `expediente_desistimiento` | Cuadro nuevo, o campos en el expediente | Requerimiento del núm. 1 y última actuación que impulsa el núm. 2 |
| `liquidaciones_titulo` y `liquidaciones_titulo_abono` | Cuadros nuevos | Cada liquidación de pagaré o letra y sus abonos. No usa `expensas_ph` |
| `inmuebles_ph.estado` | Columna nueva | Activo o inactivo. Valor inicial: activo |
| `inmueble_estados` | Cuadro nuevo | Historial de motivos, igual que el de los procesos |
| `contacto_canales` | Cuadro nuevo | Correos y teléfonos, principal, fuente, fecha y veces |
| `contactos.email` y `contactos.telefono` | Se dejan | El principal se copia aquí también, para lo que aún lee esas columnas |

No se propone, en esta fase, quitar la columna `naturaleza` ni reescribir la calculadora de cuotas.

---

## 10. Qué verá usted en pantalla

| Dónde | Qué cambia |
| :--- | :--- |
| Radicar proceso | Primero el tipo y la calidad. El formulario pide lo de ese tipo (conjunto, título o tutela) y marca nuestro cliente y la contraparte |
| Ficha del expediente | Calidad, nuestro cliente y contraparte. La escalera es la del tipo. El reloj dice Abogado, Juzgado o Contraparte. Las alertas dicen “riesgo” u “oportunidad” |
| Lista de expedientes e informes | Filtro por calidad. La cartera no mezcla la defensa |
| Menú | “Suspensiones de términos”, para cargar un acuerdo nacional o el cierre de un juzgado |
| Menú | “Liquidar título”, al lado de “Liquidador” (ese sigue siendo el de cuotas) |
| Conjunto, lista de apartamentos | Interruptor Activo/Inactivo, motivo e historial |
| Contacto | Lista de teléfonos y de correos, con una marca en el principal y la fuente |

Lo prejurídico de cobro sigue igual hasta que se demande. Si el prejurídico es de defensa del deudor, queda fuera de cartera y de mensajes. **A VALIDAR 12.**

---

## 11. Riesgos

| Riesgo | Cómo se cuida |
| :--- | :--- |
| Clasificar mal un proceso viejo | La lista de revisión. Lo dudoso no se aplica solo. Cada fila guarda el motivo |
| Un plazo legal mal contado | Lo marcado **A VALIDAR** no se carga como automático |
| El reloj de un juzgado no encuentra el nombre | Solo aplican las suspensiones de todo el país hasta que el nombre coincida |
| La calculadora nueva no debe alterar las cuotas | Es otro módulo. No escribe en las cuotas del apartamento |
| Inactivar un apartamento y “perder” el proceso | El proceso no se apaga solo. Hay un aviso |
| SMS al número viejo | Se copia como principal. Hasta que usted cambie la estrella, siguen usando ese número |
| Dos principales | El programa no deja dos estrellas del mismo tipo |
| Poner mal la calidad y cobrarle a un cliente | El proceso de defensa no entra a cartera, cartas, CRM, SMS ni WhatsApp. Además el envío se bloquea si el destinatario es nuestro cliente |
| La misma persona, cliente en un caso y deudor en otro | Queda en **A VALIDAR 11** antes de decidir si el bloqueo es total |
| Tutela: fallo e impugnación en días hábiles | Es propuesta pendiente. Los otros plazos de tutela siguen en **A VALIDAR 3** |

---

## 12. Cómo se partiría el trabajo

Cada fila es un paquete que se puede revisar y frenar sin publicar el resto. No hay fechas de calendario: el orden es el de la tabla.

| Paquete | Qué incluye | Qué no incluye |
| :--- | :--- | :--- |
| 1 | Cuadros de tipos, etapas y plazos, y la pantalla para verlos y editarlos | No cambia expedientes ni el reloj todavía |
| 2 | Columna del tipo, columna de calidad y la lista de revisión. Usted aprueba. Luego se llenan los casos claros y la calidad demandante de los cobros actuales | No reclasifica verbales ni conflictos. Todavía no cambia el reloj |
| 2b | Candado de cobro: cartera, tableros, cartas, CRM, SMS y WhatsApp ignoran la defensa y rechazan el envío a nuestro cliente | No cambia los textos de las cartas |
| 3 | El reloj lee el plazo del tipo, lo cruza con la calidad (Abogado, Juzgado o Contraparte) y usa el calendario de suspensiones | Sin desistimiento tácito todavía |
| 4 | Las dos reglas del art. 317, con los avisos | — |
| 5 | Calculadora de títulos, pantalla aparte | La de cuotas queda igual |
| 6 | Estado del apartamento y su historial | — |
| 7 | Varios correos y teléfonos; SMS y WhatsApp usan el principal | Sin conexión a DataCrédito |

El paquete 1 se puede mirar solo. El 2b y el 3 necesitan el 2. El 4 necesita el 3. El 5, el 6 y el 7 pueden ir en paralelo después del 1. El candado del 2b no espera al reloj.

---

## 13. Propuestas suyas, pendientes de confirmación

Esto ya lo indicó usted. Queda escrito como propuesta, no como decisión cerrada. Si algo no coincide con lo que quiere, se corrige antes de programar.

| Tema | Propuesta |
| :--- | :--- |
| Art. 317 núm. 1 | 30 días hábiles (art. 118). Se corta cuando usted marca “carga cumplida” |
| Art. 317 núm. 2 | Un año, o dos si ya hay sentencia o auto de seguir adelante. Tiempo de almanaque. Cualquier actuación lo reinicia, salvo que la marque “no impulsa” |
| Restitución y verbal | Traslado de 20 días hábiles (art. 369). Si es de mínima cuantía y va como verbal sumario, 10 días hábiles (art. 391). Aviso mensual de cánones (art. 384) |
| Monitorio | 10 días hábiles (art. 421). Mínima cuantía = 40 salarios mínimos mensuales, guardados por año (no un peso fijo) |
| Tutela | Fallo: 10 días hábiles. Impugnación: 3 días hábiles. Desacato: el plazo se copia del auto |
| Certificado de cuotas | Ley 675 de 2001, art. 48 |
| Calculadora de títulos | Tasa efectiva anual, tope de usura, sin interés sobre interés y sin honorarios en esta fase |
| Alertas | Prendidas: chequeo del art. 538, art. 90 y art. 121. Se conservan los 15 días de cautelares y los 30 de notificación |
| Mensajes | SMS y WhatsApp usan el teléfono principal. DataCrédito se escribe a mano |

El tercer dueño del reloj, **Contraparte**, ya no está en duda: hace parte de este diseño. El antiguo punto 16 queda cerrado.

---

## 14. Lo que sigue A VALIDAR

Solo lo que todavía no tiene respuesta. Lo de la sección 13 no se repite aquí.

| N.º | Punto |
| :--- | :--- |
| 1 | La lista de procesos en los que el art. 317 no se aplica. No se copia completa en este papel |
| 2 | Insolvencia: números de artículo y días de la audiencia. El art. 535 vigente habla de gratuidad, no de admisión. Parte del trámite es en conciliación o notaría, no en juzgado |
| 3 | Tutela: si los 2 días de envío al superior, los 20 días del fallo de segunda y las 48 horas de cumplimiento también son días hábiles, como el fallo y la impugnación |
| 4 | Qué certificado de usura topa el título (comercial, consumo u otro). La tasa pactada ya se propone efectiva anual |
| 5 | Los procesos verbales que ya existen no se convierten solos. Quedan en la lista para que usted elija el tipo |
| 6 | Si un ejecutivo tiene cuotas de administración y además pagaré o letra, no se clasifica solo |
| 7 | La factura no entra sola al ejecutivo singular hasta que usted diga si es título |
| 8 | Inactivar un apartamento con proceso vivo solo avisa; no apaga el proceso |
| 9 | Tercero o llamado en garantía: si se ofrece como calidad, en qué tipos, y si queda fuera de la cartera igual que una defensa |
| 10 | En tutela, el vinculado se trata como defensa (fuera de cobro), igual que el accionado. Confirme si alguna vez el vinculado es un acreedor al que sí hay que cobrar |
| 11 | Si la misma persona es nuestro cliente en un caso de defensa y deudor en otro de cobro, el candado le cierra todo cobro o solo el expediente donde lo defendemos |
| 12 | Un prejurídico en el que asesoremos al deudor, antes del juzgado, también queda fuera de cartera, SMS y WhatsApp |
| 13 | En el art. 121, cuando somos demandados y la demora del juzgado nos favorece, el aviso queda solo informativo, sin tarea |
