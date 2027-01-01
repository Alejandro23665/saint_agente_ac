# Saint · Rediseño visual y conversión

La primera versión local de la portada permite probar un pedido antes del registro. El resto de este documento propone el trabajo del panel y la medición comercial. Las propuestas internas requieren validación visual con una sesión de prueba.

## Dirección de arte

Conservar el logotipo de Saint. Usar azul tinta #102443 para títulos, azul #0756D9 para la acción principal, blanco y fondos fríos #F5F8FD para separar áreas. Reservar el ámbar de marca para acentos puntuales. Cada estado combina texto y color.

En la portada, un titular grande de tres líneas presenta el resultado y el ejemplo de la derecha lo demuestra. En el panel, reducir el título a 28–32 px, el cuerpo a 15–16 px y las etiquetas a 13–14 px. Alinear importes a la derecha con cifras tabulares. Usar una escala de separación de 4, 8, 12, 16, 24 y 32 px. Reservar sombras para elementos flotantes. En listas densas, preferir filas y separadores finos.

### Composición propuesta para Inicio

| Zona | Escritorio | Teléfono |
|---|---|---|
| Navegación | Barra lateral agrupada en Atención, Ventas, Agente y Negocio. Selector de empresa arriba. | Inicio, Chats, Pedidos y Más, según permisos. |
| Cabecera | Nombre del negocio, búsqueda y estado del agente. | Negocio activo y estado accionable. |
| Primera vista | Conversaciones que requieren intervención y pedidos que esperan revisión. Cada fila abre el elemento correspondiente. | Una lista priorizada y filtros por tarea. |
| Segunda zona | Próximos seguimientos y accesos frecuentes. | Seguimientos en orden de vencimiento. |
| Negocio nuevo | Reemplazar las listas vacías por el próximo paso de configuración. | Una tarea a la vez con opción de continuar después. |

## Módulos y orden de entrega

| Fase | Módulo | Trabajo y beneficio | Comprobación |
|---|---|---|---|
| 1 | 01 · Sistema visual | Crear componentes comunes de botón, campo, tabla, estado, diálogo y aviso. Reducir variaciones entre pantallas. | Galería con foco, error, espera, vacío y deshabilitado. |
| 1 | 02 · Landing y ventas | Portada centrada en la prueba gratuita, demo, pasos, planes y dudas. Mostrar el valor antes de pedir datos. | Comparar altas y clientes por visitante. Primera versión local disponible. |
| 1 | 03 · Acceso y registro | Explicar la prueba, corregir enlaces de documentos y ofrecer un contacto de recuperación. | Completar registro y localizar ayuda en móvil. |
| 1 | 04 · Activación y canales | Guiar negocio, horario, WhatsApp e Instagram con progreso recuperable. | Medir tiempo hasta conectar el primer canal y probar una respuesta. |
| 2 | 05 · Inicio y navegación | Priorizar tareas y unificar rutas, buscador y permisos. Resolver el acceso contradictorio a Pedidos. | Abrir la misma lista desde Inicio y el buscador con el mismo rol. |
| 2 | 06 · Conversaciones | Integrar bandeja, historial y comentarios de Instagram. Mostrar quién atiende y permitir relevo humano. | Abrir un chat y volver sin perder selección, filtro ni posición. |
| 2 | 07 · Cotizaciones y pedidos | Selección explícita de cliente, totales legibles, estado de pago separado del despacho. | Preparar una cotización, revisar destinatario y distinguir filtro vacío de error. |
| 3 | 08 · Clientes y embudos | Ficha con contexto, responsable y próxima acción. Vista de lista alternativa al tablero. | Cambiar etapa desde móvil sin arrastrar. |
| 3 | 09 · Seguimientos y campañas | Separar tareas individuales y envíos masivos. Previsualizar destinatarios y horario. | Revisar alcance y salir sin enviar. |
| 3 | 10 · Agente y calidad | Reunir personalidad, intenciones, reglas, pruebas y versiones. | Comparar una respuesta antes y después de editar sin publicar. |
| 3 | 11 · Catálogo y conocimiento | Unificar productos, documentos y fuentes. Mostrar vigencia y errores de importación. | Localizar una fuente fallida y reintentar solo esa carga. |
| 4 | 12 · Cuenta y administración | Separar equipo, permisos, consumo, preferencias y administración global. | Validar recorridos de dueño, agente y administrador por separado. |

Cada entrega incluye teclado, foco visible, zoom, pantallas estrechas, estados de red y revisión con datos de ejemplo. Validar primero Inicio, Bandeja y Pedidos con el mismo sistema visual antes de extenderlo a los demás módulos.

## Módulo 02 · Implementación local

La [landing](http://127.0.0.1:5173/landing) destaca el registro en la portada y bajo cada precio. La navegación mantiene el acceso a la demo actual de pedidos, pendiente de actualizar para reflejar el panel vigente. La portada y el registro consultan `GET /registration/trial` para indicar el plazo y el límite de respuestas que se aplican al crear el negocio. Si la consulta falla, se mantiene el acceso al registro sin publicar cifras sin verificar.

El navegador emite `saint:conversion` en `window`. El campo `detail.event` identifica la acción. El sitio no guarda estos eventos ni los remite a terceros.

| Eventos | Interpretación |
|---|---|
| `landing_view` | Apertura de la página. Una vista puede repetirse para el mismo visitante. |
| `demo_open`, `demo_verify`, `demo_complete` | Clic para acceder a la demo, verificación y cierre ficticios. También se puede llegar a la demo desplazándose. |
| `signup_click`, `signup_success` | Acceso al registro por ubicación y alta aceptada por el servidor. El alta también se emite si se llegó directamente al formulario. |
| `plan_contact`, `sales_contact` | Clic en el enlace del plan y ciclo elegido o en el contacto general. La conversación y el pago se confirman por separado. |

Para medir el embudo real falta conectar un sistema de analítica, definir atribución y conciliar activaciones y pagos. Verificar la oferta de canales de cada plan antes de lanzar campañas.

## Cómo saber si la landing consigue clientes

**Resultado comercial propuesto** — Negocios nuevos con primer pago confirmado en 30 días por cada 100 visitantes únicos elegibles. Acordar la ventana con ventas según la duración real de la prueba. Excluir personal, usuarios actuales y pruebas. Contar cada negocio una sola vez aunque use registro y WhatsApp.

| Etapa | Señal a registrar | Pregunta que responde |
|---|---|---|
| Visita | Entrada, variante, canal y tipo de dispositivo | ¿Qué público llega? |
| Interés | Demo iniciada y pedido ficticio completado | ¿Se entiende el producto? |
| Registro | Clic por ubicación, formulario iniciado y cuenta creada con éxito | ¿Dónde se abandona el alta? |
| WhatsApp | Clic por plan y ciclo, conversación recibida y oportunidad calificada en CRM | ¿Hay consultas reales después del clic? |
| Activación | Primer canal conectado y primera respuesta satisfactoria | ¿El negocio consigue utilizar Saint? |
| Venta | Primer pago de la suscripción confirmado por negocio | ¿Qué origen genera clientes? |

**Experimento inicial** — Comparar la versión anterior y la nueva con asignación estable por visitante y tráfico equivalente. Definir muestra y duración con la tasa base y el cambio mínimo relevante. Revisar registros por visitante como señal temprana y esperar a que madure la ventana de pago. Si suben las altas y cae la activación, revisar la promesa y el primer uso antes de aumentar inversión. Con poco tráfico, observar tareas con negocios reales y evitar conclusiones estadísticas prematuras.

**Antes de publicar** — Confirmar la vigencia de la prueba, canales incluidos, precios, soporte y documentos del registro. Añadir casos reales solo con autorización y resultados verificables. Configurar la medición sin texto de chats, teléfonos ni correos en los eventos. El rediseño local no incorpora un proveedor de analítica.
