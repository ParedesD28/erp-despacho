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
| Pelota | Quién tiene que actuar ahora: el **Abogado** (la firma), el **Juzgado**, o la **Contraparte**. |
| A VALIDAR | No estoy seguro del punto de derecho o de la costumbre del despacho. No se carga al programa hasta que usted lo confirme. |
| Aditivo | Solo se agregan cuadros o columnas. No se borra lo que ya existe. |

Hoy el programa solo deja dos “naturalezas”: **EJECUTIVO** o **VERBAL**, y una sola escalera de 9 escalones para todos. Los plazos (subsanar 5 días, excepciones 10, liquidar 10, etc.) son los mismos para todos. Este diseño propone un tipo propio, con su escalera y sus plazos, editables después sin tocar código.

---

## 1. Los siete tipos

| Código interno | Nombre en pantalla | Para qué sirve | Norma de cabecera |
| :--- | :--- | :--- | :--- |
| `EJECUTIVO_PH` | Ejecutivo de propiedad horizontal | Cobro de cuotas de administración | CGP (proceso ejecutivo) y Ley 675 de 2001. El artículo exacto del certificado de deuda: **A VALIDAR 12** |
| `EJECUTIVO_SINGULAR` | Ejecutivo singular | Pagaré, letra de cambio y, si usted lo confirma, factura | CGP arts. 422 y siguientes; Código de Comercio para el título |
| `MONITORIO` | Monitorio | Cobro de una deuda de dinero, de contrato, ya exigible y de mínima cuantía | CGP arts. 419 y 421 |
| `RESTITUCION` | Restitución de inmueble arrendado | Que devuelvan el inmueble arrendado | CGP art. 384 (es un verbal con reglas propias) |
| `INSOLVENCIA_PNNC` | Insolvencia de persona natural no comerciante | Negociar deudas o liquidar el patrimonio de quien no es comerciante | CGP, título de insolvencia. El art. 531 describe el fin. Los demás números: **A VALIDAR 8** |
| `TUTELA` | Acción de tutela | Tutela, impugnación y desacato | Constitución art. 86 y Decreto 2591 de 1991 |
| `VERBAL` | Verbal civil o comercial | El verbal ordinario que no es restitución ni monitorio | CGP, proceso verbal |

Los plazos de **días** se proponen en días hábiles judiciales, salvo la tutela y los años del desistimiento tácito, que van en tiempo de almanaque. Donde la cuenta puede discutirse, está marcado **A VALIDAR**.

Usted podrá, más adelante, cambiar el número de días o el nombre de una etapa en una pantalla de administración. Lo de este papel es el **catálogo inicial**.

En las excepciones del ejecutivo, el término legal es de la contraparte. La propuesta es seguir mostrándolo en el Abogado, como hoy, para no dejarlo vencer. Si prefiere un tercer color “Contraparte”, es **A VALIDAR 16**.

---

## 2. Escalera y plazos de cada tipo

En todas las tablas, “Pelota” es quién debe mover el caso. “Base” es el artículo. Si la base dice **A VALIDAR**, el número de días no entra al programa hasta su visto bueno.

### 2.1 Ejecutivo de propiedad horizontal y ejecutivo singular

La escalera es la misma. Cambia el papel que se cobra y la calculadora (la de cuotas, que ya existe, o la nueva de títulos). No se toca la calculadora de cuotas.

| Orden | Etapa | Plazo | Pelota | Base |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Presentación de la demanda | Ninguno (ya se radicó) | Juzgado | CGP, demanda ejecutiva |
| 2 | Inadmisión | 5 días hábiles para subsanar | Abogado | CGP art. 90 |
| 3 | Mandamiento de pago | El juzgado no tiene un día fijo para librarlo | Juzgado | CGP, ejecutivo |
| 4 | Aviso interno: que a usted le notifiquen el mandamiento | 30 días hábiles desde la radicación | Juzgado | CGP art. 90, último inciso (si no, el año del art. 121 corre desde la demanda). ¿Quiere esta alerta? **A VALIDAR 17** |
| 5 | Medidas cautelares | El programa hoy pone 15 días hábiles a la firma | Abogado | Es costumbre del programa, no un artículo único. **A VALIDAR 18** |
| 6 | Notificación del mandamiento al deudor | El programa hoy pone 30 días hábiles a la firma | Abogado | Tampoco es un artículo único de “30 días para notificar”. Si el juez requiere, entra el art. 317 núm. 1. **A VALIDAR 18** |
| 7 | Excepciones de mérito | 10 días hábiles desde la notificación | Abogado (vigila; el término es del demandado) | CGP art. 442. Dueño en pantalla: **A VALIDAR 16** |
| 8 | Traslado y decisión (seguir adelante o sentencia) | Sin día fijo | Juzgado | CGP, ejecutivo |
| 9 | Liquidación del crédito | 10 días hábiles | Abogado | CGP art. 446 (ya está así en el programa) |
| 10 | Terminación | Ninguno | Juzgado | Pago, acuerdo o archivo |

### 2.2 Monitorio

| Orden | Etapa | Plazo | Pelota | Base |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Demanda | Solo cabe si la deuda es de dinero, viene de un contrato, está determinada, ya se puede cobrar y es de **mínima cuantía** | Abogado, al armarla | CGP art. 419. El valor en pesos de la mínima cuantía de 2026: **A VALIDAR 6** |
| 2 | Requerimiento de pago | 10 días para pagar o explicar por qué no debe, con pruebas | Contraparte; el Abogado vigila | CGP art. 421. ¿Esos 10 días se cuentan hábiles? Propuesta: sí. **A VALIDAR 7** |
| 3 | Si paga | El proceso termina | Juzgado | CGP art. 421 |
| 4 | Si no dice nada | Sentencia sin recursos y sigue la ejecución | Juzgado | CGP art. 421 |
| 5 | Si se opone | El asunto pasa a verbal sumario. Usted tiene 5 días hábiles para pedir más pruebas | Abogado | CGP art. 421 |
| 6 | Audiencia | La del verbal sumario | Juzgado | CGP art. 392, citado por el art. 421 |

### 2.3 Restitución de inmueble arrendado

| Orden | Etapa | Plazo | Pelota | Base |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Demanda, con el contrato o prueba sumaria | Ninguno al radicar | Abogado | CGP art. 384 núm. 1 |
| 2 | Inadmisión | 5 días hábiles para subsanar | Abogado | CGP art. 90 |
| 3 | Admisión y notificación | La dirección del arrendatario es el inmueble, salvo pacto distinto | Juzgado notifica; Abogado vigila | CGP art. 384 núm. 2 |
| 4 | Traslado para oponerse | Si no se opone, el juez ordena la restitución en sentencia | Contraparte | CGP art. 384 núm. 3. El número de días **no está en el 384**: es el traslado del verbal que el juez le dé. Verbal ordinario o sumario (10 días, art. 391): **A VALIDAR 4** |
| 5 | Falta de pago | El demandado no es oído hasta consignar lo que la demanda dice que debe, o mostrar los recibos de los 3 últimos períodos | Contraparte | CGP art. 384 núm. 4 |
| 6 | Cánones que se causan durante el proceso | Hay que consignarlos en ambas instancias. Si no, deja de ser oído | Contraparte, y el Abogado vigila cada período | CGP art. 384 núm. 4. No hay un solo día fijo. Cómo avisar cada mes: **A VALIDAR 5** |
| 7 | Mejoras | Solo si las alega al contestar; se tratan como excepción | Contraparte | CGP art. 384 núm. 4 |
| 8 | Sentencia y entrega | Sin día fijo en esta propuesta | Juzgado | CGP art. 384 |

### 2.4 Insolvencia de persona natural no comerciante

Esto **no es** la insolvencia de sociedades (Ley 1116). Si la persona controla sociedades, esa ley es la otra. El art. 532 lo dice.

Muchos trámites de negociación ocurren en un **centro de conciliación o en una notaría**, no en un juzgado. El reloj “Juzgado” solo aplica cuando el expediente ya está en un despacho judicial (sobre todo la liquidación del patrimonio).

| Orden | Etapa | Plazo que se propone cargar | Pelota | Base |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Solicitud (negociar, convalidar un acuerdo privado, o liquidar) | Ninguno | Abogado o el deudor, según quién pida | CGP art. 531 |
| 2 | Chequeo de cesación de pagos | Lista, no es un reloj: dos o más deudas con dos o más acreedores, con más de 90 días, **o** dos o más ejecutivos; y que eso sea al menos la mitad del pasivo | Abogado revisa la declaración | CGP art. 538, según la guía de la Procuraduría. Confirmar que quiere esta lista en pantalla: **A VALIDAR 9** |
| 3 | Reparto: conciliación, notaría o juzgado | Sin número de días en este papel | Según el trámite | El art. 535 **ya no** es el de admisión: hoy habla de gratuidad. Los días de la audiencia de negociación: **A VALIDAR 8** |
| 4 | Audiencia de negociación | No se inventa un día | Conciliador o notario | **A VALIDAR 8** |
| 5 | Acuerdo de pago, o fracaso | Los días del acuerdo son los que el acta diga, no una cifra fija de la ley | Abogado vigila el cumplimiento | **A VALIDAR 8** |
| 6 | Liquidación patrimonial (ya judicial) | Sin cifra fija en este papel | Juzgado | **A VALIDAR 8** |
| 7 | Terminación | Ninguno | Juzgado o el centro, según el trámite | — |

Hasta que usted confirme los días, este tipo **no dispara plazos automáticos**. Solo guarda la etapa y muestra “término no determinado”, como ya hace la fase 1.

### 2.5 Tutela, impugnación y desacato

En tutela los días se proponen de **almanaque** (cuentan festivos y el receso). La razón: el Decreto 2591 dice que todos los días y horas son hábiles para presentar la tutela, y en la práctica los 10 días del fallo se cuentan corridos. Confirmar esa costumbre del despacho: **A VALIDAR 10**.

| Orden | Etapa | Plazo | Pelota | Base |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Presentación | Se puede presentar cualquier día | Abogado | Decreto 2591 art. 1 |
| 2 | Corrección, si el juez no entiende el hecho | 3 días | Abogado | Decreto 2591 art. 17 |
| 3 | Fallo de primera instancia | 10 días desde la presentación | Juzgado | Decreto 2591 art. 29 |
| 4 | Notificación del fallo | Al día siguiente de proferido | Juzgado | Decreto 2591 art. 30 |
| 5 | Impugnación | 3 días desde la notificación | Abogado, si nos interesa impugnar o responder | Decreto 2591 art. 31 |
| 6 | Envío al superior | 2 días desde la impugnación bien presentada | Juzgado | Decreto 2591 art. 32 |
| 7 | Fallo de segunda | 20 días desde que el superior recibe el expediente | Juzgado | Decreto 2591 art. 32 |
| 8 | Envío a la Corte Constitucional | 10 días desde que queda en firme la segunda instancia, si no hubo impugnación el envío es al día siguiente del fallo | Juzgado | Decreto 2591 arts. 31 y 32 |
| 9 | Cumplimiento de una tutela concedida | El juez pone el plazo, y no puede pasar de 48 horas | Quien deba cumplir; el Abogado vigila | Decreto 2591 arts. 27 y 29 núm. 5 |
| 10 | Incidente de desacato | El decreto no dice un número fijo de días para oír al renuente. El juez lo señala en el auto | El plazo se escribe a mano, copiado del auto | Decreto 2591 arts. 27 y 52. **A VALIDAR 11**: no se inventa un “3 días” |

La sanción de desacato (arresto hasta 6 meses y multa hasta 20 salarios mínimos) va en consulta al superior cuando se impone. Eso se anota como etapa “Consulta del desacato”, sin un día que la ley no da.

### 2.6 Verbal civil o comercial

| Orden | Etapa | Plazo | Pelota | Base |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Demanda | Ninguno al radicar | Abogado | CGP, proceso verbal |
| 2 | Inadmisión | 5 días hábiles | Abogado | CGP art. 90 |
| 3 | Admisión | Sin día fijo | Juzgado | CGP |
| 4 | Contestación | **A VALIDAR 4** si este verbal usa 20 días o el sumario de 10 (art. 391) | Contraparte; el Abogado vigila | El art. 391 sí dice 10 días, pero es el **verbal sumario**. El ordinario no quedó fijado en este papel |
| 5 | Excepciones previas | Van en reposición contra el auto admisorio, en el sumario | Abogado | CGP art. 391, solo si es sumario |
| 6 | Audiencia inicial | Sin día fijo | Juzgado | CGP art. 372 |
| 7 | Audiencia de instrucción y juzgamiento | Sin día fijo | Juzgado | CGP art. 373 |
| 8 | Sentencia | Sin día fijo de la firma. El art. 121 pone un año al juzgado desde la notificación del admisorio, y 6 meses en segunda | Juzgado | CGP art. 121. ¿Quiere esa alerta de “el juzgado va largo”? **A VALIDAR 17**, junto con la del art. 90 |
| 9 | Recursos | Reposición o apelación: 3 días hábiles | Abogado | CGP arts. 318 y 322 (ya están en el programa) |
| 10 | Terminación | Ninguno | Juzgado | — |

---

## 3. Cómo pasan los procesos que ya existen

No se borra la columna vieja (`naturaleza` sigue siendo EJECUTIVO o VERBAL). Se agrega una columna nueva, vacía al principio: el tipo de esta fase 2.

Antes de escribir nada, el programa muestra una **lista de revisión**: expediente, lo que dice hoy, el tipo que propone y el motivo. Usted puede corregir fila por fila. Solo después pulsa “Aplicar los que están claros”.

| Lo que ya está guardado | Tipo que se propone | ¿Se aplica solo? |
| :--- | :--- | :--- |
| Ejecutivo y la obligación principal es cuotas de administración (o el saldo sale de expensas del apartamento) | Ejecutivo de PH | Sí, y queda anotado el motivo |
| Ejecutivo y la obligación principal es pagaré o letra, sin cuotas de administración | Ejecutivo singular | Sí |
| Ejecutivo y la obligación es factura | Ejecutivo singular, con la marca “revisar si es título” | No, hasta que usted confirme. **A VALIDAR 21** |
| Ejecutivo y la obligación es “otra”, sin cuotas | Ejecutivo singular, con marca de revisión | No |
| Ejecutivo con las dos señales (cuotas y además pagaré o letra) | Ninguno | No. Lista de conflictos. **A VALIDAR 20** |
| Verbal | Ninguno | No. Puede ser restitución, verbal civil u otra cosa. **A VALIDAR 19** |
| Cartera prejurídica (todavía no hay juzgado) | Ninguno | No. Sigue en cobro. Cuando se demande, usted elige el tipo |

La regla es explícita y se puede volver a leer: cada fila guardará el motivo (“obligación principal = cuotas de administración”). Lo dudoso no se adivina.

---

## 4. Reloj

### 4.1 Calendario de suspensiones

Hoy el reloj ya salta sábados, domingos, festivos, Semana Santa y el 20 de diciembre al 10 de enero. Eso se queda.

Se agrega un calendario de **cierres extra**:

| Alcance | Ejemplo | Efecto |
| :--- | :--- | :--- |
| Todo el país | Acuerdo del Consejo Superior de la Judicatura | Esos días no cuentan en ningún plazo de días hábiles |
| Un juzgado | Cierre por calamidad o paro de esa sede | Solo los procesos de ese juzgado |

Cada cierre tiene: fecha inicial, fecha final, motivo, quién lo escribió y un enlace o número del acuerdo. Se puede borrar de la lista activa sin perder el historial (queda anulado, no desaparece).

Los años y los plazos de tutela en días calendario **no** se pausan por este calendario, salvo que usted diga lo contrario. **A VALIDAR 10** cubre la tutela. Los años del art. 317 núm. 2 sí se alargan si caen en día no hábil, porque así lo dice el art. 118, pero no se “suspenden” día por día.

Riesgo: el juzgado hoy es un texto libre (“Juzgado 1” y “Juzgado Primero…” no son el mismo texto para la máquina). La suspensión de un juzgado solo aplica cuando el nombre coincide, ignorando mayúsculas. El resto solo recibe las suspensiones nacionales. Arreglar los nombres es un trabajo aparte.

### 4.2 Desistimiento tácito (art. 317)

Son dos relojes distintos. Los dos se ven en el expediente.

**Número 1 — le exigieron una carga.** El juez ordena cumplir algo en 30 días (subsanar, notificar, integrar el contradictorio, etc.). Si no se cumple, puede declarar desistida esa actuación y condenar en costas.

| Pieza | Propuesta |
| :--- | :--- |
| Cuándo empieza | El día siguiente a la notificación del requerimiento |
| Cuánto | 30 días |
| Qué días | Hábiles judiciales (art. 118: no cuentan vacancia ni día en que el juzgado esté cerrado). **A VALIDAR 1** si el despacho los viene contando de otra forma |
| Pelota | Abogado |
| Qué lo corta | Cumplir lo que pidió el auto. Un memorial que no cumple eso no corta el plazo (criterio de la Corte Suprema). **A VALIDAR 2**: el programa, al principio, cortará el plazo solo cuando usted marque “carga cumplida”. No adivina |

**Número 2 — el expediente está quieto.** Sin requerimiento previo.

| Pieza | Propuesta |
| :--- | :--- |
| Cuándo empieza | El día siguiente a la última notificación, diligencia o actuación |
| Cuánto | 1 año. Si ya hay sentencia en firme a favor del demandante, u orden de seguir adelante la ejecución: 2 años |
| Qué tiempo | De almanaque (art. 118: vence el mismo día del año siguiente; si no existe ese día, el último del mes; si cae inhábil, el hábil siguiente) |
| Qué lo corta | Una actuación que de verdad impulse el proceso. **A VALIDAR 2**: al principio, cualquier actuación que usted registre reinicia el año, y podrá marcar una como “no impulsa” |
| No cuenta | El tiempo en que las partes suspendieron el proceso de común acuerdo (art. 317, literal a) |
| Aviso | Amarillo a los 9 meses (o a los 21 si el plazo es de 2 años) y rojo el último mes |

Hay casos en los que el artículo no se aplica. La lista legal no se copia aquí completa. **A VALIDAR 3.**

### 4.3 Plazos según el tipo

El reloj deja de usar la lista única para todos. Lee los plazos del tipo de ese expediente. Si el tipo no tiene un plazo para lo que pasó, o el tipo está en la lista de revisión, sigue la regla de la fase 1: **Abogado**, con el aviso “Término no determinado”. No se deja la casilla en blanco.

---

## 5. Calculadora de títulos valores

Al lado de la calculadora de cuotas de administración, que **no se modifica**.

Sirve para pagaré, letra y, si usted lo incluye, factura. No lee las cuotas del apartamento ni crea cuotas nuevas.

| Dato que usted escribe | Para qué |
| :--- | :--- |
| Capital | La suma del título |
| Fecha de exigibilidad | Desde cuándo corre el interés |
| Tasa pactada | La del título |
| Tope | La tasa de usura certificada que el programa ya guarda, del período correspondiente. No puede cobrar por encima |
| Abonos | Fecha y valor de cada pago |
| Fecha de corte | Hasta qué día liquida |

Orden del abono, si el deudor no dijo a qué deuda lo aplicaba (Código Civil art. 1653, la misma idea que ya usa la bolsa de las cuotas): primero intereses, después capital. Si hay varios capitales, el más viejo primero. Si el deudor sí indicó la imputación, se respeta la que usted escriba.

| Decisión | Propuesta |
| :--- | :--- |
| Interés sobre interés | No. Solo interés sobre el capital que sigue debiendo. **A VALIDAR 14** |
| Cuál certificado de usura (consumo, comercial, otra) | **A VALIDAR 13** |
| Si la tasa pactada se escribe mensual o efectiva anual | **A VALIDAR 13** |
| Honorarios | No se copian los de la calculadora de cuotas. En esta fase la pantalla no calcula honorarios, salvo que usted pida un porcentaje editable. **A VALIDAR 15** |

La pantalla muestra, abono por abono, cuánto se fue a intereses y cuánto a capital, y el saldo. Se puede bajar a PDF o Excel, igual que la otra calculadora, en un paso posterior. Esta fase deja el cálculo y la vista.

---

## 6. Unidades (apartamentos) activas o inactivas

Hoy un proceso se puede inactivar, con motivo e historial. Un apartamento **sin proceso** no. Hace falta porque hay unidades que ya no se cobran y no tienen expediente.

No se borra el apartamento. Se marca.

| Dato | Regla |
| :--- | :--- |
| Estado | Activo o inactivo. Los que ya existen quedan **activos** |
| Para inactivar | Motivo obligatorio (al menos una frase), fecha y usuario |
| Para activar de nuevo | También queda en el historial, con usuario y fecha |
| Historial | No se edita ni se borra |
| Listas | Por defecto se ven las activas. Hay un filtro “ver inactivas” |
| Proceso vivo | Si el apartamento tiene un proceso activo, el programa **avisa** y no apaga el proceso solo. **A VALIDAR 22** |
| Cobro y SMS | Una unidad inactiva no sale en campañas nuevas. Lo ya enviado no se toca |

---

## 7. Varios correos y teléfonos por persona

Hoy cada contacto tiene un solo correo y un solo teléfono. Esos campos **se quedan**, para no romper lo que ya lee el programa. Además se abre una lista.

| Dato de cada correo o teléfono | Regla |
| :--- | :--- |
| Valor | El número o el correo |
| Principal | Uno solo de teléfono y uno solo de correo. El resto son adicionales |
| Fuente | Por ejemplo DataCrédito, el deudor, un juzgado, o “ya estaba en el programa” |
| Fecha de reporte | Cuándo se conoció |
| Veces reportado | Cuántas veces apareció esa fuente. Sube cuando usted (o luego una carga) lo vuelve a registrar |

Lo que hoy está en el contacto se copia como **principal**, fuente “ya estaba en el programa”, sin inventar una fecha de DataCrédito.

SMS y WhatsApp pasan a usar el teléfono principal. **A VALIDAR 23.**

En esta fase **no hay conexión automática con DataCrédito**. Solo un lugar para anotar lo que alguien copie. **A VALIDAR 24.**

---

## 8. Qué se agrega en la base (sin borrar nada)

Nombres técnicos, para quien programe. En pantalla usted no ve estos nombres.

| Qué | Tipo de cambio | Para qué |
| :--- | :--- | :--- |
| `tipos_tramite` | Cuadro nuevo | Los siete tipos |
| `tipos_tramite_etapa` | Cuadro nuevo | Escalera de cada tipo, con el orden |
| `tipos_tramite_plazo` | Cuadro nuevo | Días, tipo de día, pelota y artículo |
| `procesos.tipo_tramite_id` | Columna nueva, vacía al inicio | El tipo de cada expediente |
| `procesos.tipo_tramite_motivo` | Columna nueva | Por qué se clasificó así |
| `suspensiones_terminos` | Cuadro nuevo | Cierres nacionales o de un juzgado |
| `expediente_desistimiento` | Cuadro nuevo, o campos en el expediente | Requerimiento del núm. 1 y última actuación que impulsa el núm. 2 |
| `liquidaciones_titulo` y `liquidaciones_titulo_abono` | Cuadros nuevos | Cada liquidación de pagaré o letra y sus abonos. No usa `expensas_ph` |
| `inmuebles_ph.estado` | Columna nueva | Activo o inactivo. Valor inicial: activo |
| `inmueble_estados` | Cuadro nuevo | Historial de motivos, igual que el de los procesos |
| `contacto_canales` | Cuadro nuevo | Correos y teléfonos, principal, fuente, fecha y veces |
| `contactos.email` y `contactos.telefono` | Se dejan | El principal se copia aquí también, para lo que aún lee esas columnas |

No se propone, en esta fase, quitar la columna `naturaleza` ni reescribir la calculadora de cuotas.

---

## 9. Qué verá usted en pantalla

| Dónde | Qué cambia |
| :--- | :--- |
| Radicar proceso | Primero elige el tipo. El formulario pide lo de ese tipo (conjunto y apartamento, o datos del título, o datos de la tutela) |
| Ficha del expediente | La escalera es la de ese tipo. El reloj usa sus plazos. Se ven las dos alertas de desistimiento tácito |
| Menú | “Suspensiones de términos”, para cargar un acuerdo nacional o el cierre de un juzgado |
| Menú | “Liquidar título”, al lado de “Liquidador” (ese sigue siendo el de cuotas) |
| Conjunto, lista de apartamentos | Interruptor Activo/Inactivo, motivo e historial |
| Contacto | Lista de teléfonos y de correos, con una marca en el principal y la fuente |

Lo prejurídico sigue igual hasta que se demande.

---

## 10. Riesgos

| Riesgo | Cómo se cuida |
| :--- | :--- |
| Clasificar mal un proceso viejo | La lista de revisión. Lo dudoso no se aplica solo. Cada fila guarda el motivo |
| Un plazo legal mal contado | Lo marcado **A VALIDAR** no se carga como automático |
| El reloj de un juzgado no encuentra el nombre | Solo aplican las suspensiones de todo el país hasta que el nombre coincida |
| La calculadora nueva no debe alterar las cuotas | Es otro módulo. No escribe en las cuotas del apartamento |
| Inactivar un apartamento y “perder” el proceso | El proceso no se apaga solo. Hay un aviso |
| SMS al número viejo | Se copia como principal. Hasta que usted cambie la estrella, siguen usando ese número |
| Dos principales | El programa no deja dos estrellas del mismo tipo |
| Tutela contada como día de juzgado | Se propone almanaque, y queda para su confirmación |

---

## 11. Cómo se partiría el trabajo

Cada fila es un paquete que se puede revisar y frenar sin publicar el resto. No hay fechas de calendario: el orden es el de la tabla.

| Paquete | Qué incluye | Qué no incluye |
| :--- | :--- | :--- |
| 1 | Cuadros de tipos, etapas y plazos, y la pantalla para verlos y editarlos | No cambia expedientes ni el reloj todavía |
| 2 | Columna nueva y la lista de revisión. Usted aprueba. Luego se llenan solo los casos claros | No reclasifica verbales ni conflictos |
| 3 | El reloj lee el plazo del tipo, y el calendario de suspensiones | Sin desistimiento tácito todavía |
| 4 | Las dos reglas del art. 317, con los avisos | — |
| 5 | Calculadora de títulos, pantalla aparte | La de cuotas queda igual |
| 6 | Estado del apartamento y su historial | — |
| 7 | Varios correos y teléfonos; SMS y WhatsApp usan el principal | Sin conexión a DataCrédito |

El paquete 1 se puede mirar solo. El 3 necesita el 1 y el 2. El 4 necesita el 3. El 5, el 6 y el 7 pueden ir en paralelo después del 1.

---

## 12. Lista de puntos A VALIDAR

Confirme o corrija cada uno antes de programar el plazo automático.

| N.º | Punto |
| :--- | :--- |
| 1 | Los 30 días del art. 317 núm. 1 se proponen como días hábiles judiciales. Confirme si el despacho los cuenta así o en días calendario |
| 2 | Qué corta cada plazo del 317. Propuesta: el núm. 1 solo se corta cuando usted marca “carga cumplida”. El núm. 2 se reinicia con cualquier actuación registrada, y usted puede marcar una como “no impulsa” |
| 3 | La lista de procesos en los que el art. 317 no se aplica. No se copia completa en este papel |
| 4 | Restitución (art. 384) y verbal civil: ¿traslado del verbal ordinario o el de 10 días del verbal sumario (art. 391)? El 384 no dice el número |
| 5 | Cómo avisar los cánones que se causan durante la restitución (cada mes, o solo una nota fija) |
| 6 | El valor en pesos de la mínima cuantía del monitorio para el año en curso |
| 7 | Si los 10 días del art. 421 (monitorio) se cuentan hábiles. Propuesta: sí |
| 8 | Insolvencia: números de artículo y días de la audiencia. El art. 535 vigente habla de gratuidad, no de admisión. Parte del trámite es en conciliación o notaría, no en juzgado |
| 9 | Si quiere en pantalla el chequeo del art. 538 (90 días, dos acreedores, mitad del pasivo, o dos ejecutivos) |
| 10 | Tutela: confirmar días de almanaque para los 3, 10, 20 y 2 días, y las 48 horas, sin saltar festivos ni receso |
| 11 | Desacato: no hay un número de días en el decreto para oír al renuente. El plazo se copia del auto. Confirme que no quiere un plazo fijo inventado |
| 12 | Artículo exacto de la Ley 675 que da mérito ejecutivo al certificado de cuotas de administración |
| 13 | Qué tasa de usura topa el título (comercial, consumo u otra) y si la pactada se escribe mensual o efectiva anual |
| 14 | La calculadora de títulos no hace interés sobre interés. Confirme si alguna vez debe capitalizar |
| 15 | Si esa calculadora debe llevar honorarios (porcentaje editable) o ninguno en esta fase |
| 16 | En las excepciones del ejecutivo, el término es del demandado. Propuesta: seguir viéndolo en el Abogado. ¿O un dueño “Contraparte”? |
| 17 | Si quiere alertas del art. 90 (30 días para que le notifiquen el mandamiento) y del art. 121 (un año del juzgado para sentenciar) |
| 18 | Los 15 días de medidas cautelares y los 30 de notificación que hoy tiene el programa no salen de un solo artículo. ¿Siguen como plazos de la firma o se quitan? |
| 19 | Los procesos verbales que ya existen no se convierten solos. Quedan en la lista para que usted elija |
| 20 | Si un ejecutivo tiene cuotas de administración y además pagaré o letra, no se clasifica solo |
| 21 | La factura no entra sola al ejecutivo singular hasta que usted diga si es título |
| 22 | Inactivar un apartamento con proceso vivo solo avisa; no apaga el proceso. Confirme |
| 23 | SMS y WhatsApp deben usar el teléfono marcado como principal |
| 24 | DataCrédito, en esta fase, es solo un dato escrito a mano (fuente, fecha, veces). No hay enlace automático |
