# Saint · Auditoría de experiencia e interfaz

**Decisión recomendada** — Corregir primero el recorrido de pedidos y el acceso a la cuenta. Después, ajustar la portada para que se pueda entender el producto y probarlo en una pantalla pequeña.

## Alcance y evidencia

Probé la versión local con vistas de 1280 × 720 y 390 × 844 píxeles CSS. Revisé la portada en ambos tamaños. En móvil probé el pedido ficticio, el registro vacío y la ayuda para recuperar la contraseña. Restablecí la demo. No creé cuentas ni envié mensajes.

El navegador no tenía una sesión iniciada. Los hallazgos internos proceden de la lectura del código y requieren validación con una cuenta de prueba. Las medidas corresponden a estas vistas, sin dispositivo físico. Las prioridades estiman el efecto sobre una tarea y no representan tasas de abandono medidas.

## Prioridad alta

| ID | Evidencia y efecto | Cambio y prueba de aceptación |
|---|---|---|
| 01 · Pedidos desde Inicio | **Código.** El botón de la barra de estado abre siempre un aviso de módulo inactivo y dirige a Conversaciones. El directorio de destinos y el enrutador sí incluyen `/pedidos`. Una persona puede concluir que la función no existe. | Usar la misma regla de disponibilidad y permisos en ambos accesos. Con permiso, ambos deben abrir la misma lista. Sin permiso, explicar la limitación. Si son pedidos de flujos diferentes, distinguir «Pedidos de chat» y «Pedidos de cotizaciones». |
| 02 · Demo de pago | **Reproducido.** En «Así se ve tu negocio desde el panel», el pedido #0014 pasó de «Pago por verificar» a «Completado» al pulsar «Marcar completado» sin verificar. Desapareció la advertencia y quedó «Cancelar pedido». La demo enseña una secuencia contraria a su propia instrucción. | Mostrar «Verificar pago» como acción principal y explicar el requisito antes de habilitar «Marcar completado». Tras completar, retirar la cancelación directa o explicar cómo revertir. Probar ambos recorridos al restablecer la demo. Este resultado solo corresponde al simulador. |
| 03 · Recuperar acceso | **Reproducido.** «¿Olvidaste tu contraseña?» indica que soporte debe generar una contraseña temporal. El aviso no ofrece contacto ni un siguiente paso. El usuario tiene que salir a buscar ayuda. | Añadir «Contactar con soporte» con un canal confirmado y una alternativa copiable, o conectar el restablecimiento si existe. Probar desde el teléfono sin sesión iniciada. |
| 04 · Registro | **DOM.** «Términos del servicio» y «política de privacidad» apuntan a la misma raíz externa, sin identificador de sección. No se verificó el contenido del sitio externo. | Enlazar cada texto a su documento o sección correspondiente. Comprobar que cada enlace abre el contenido anunciado y conserva los datos del formulario al volver. |

## Prioridad media

| ID | Evidencia y efecto | Cambio y prueba de aceptación |
|---|---|---|
| 05 · Legibilidad en escritorio | **Visual.** A 1280 × 720, la tarjeta blanca del pedido tapa parte del menú y del mensaje del cliente. El titular ocupa cinco líneas y deja «ti.» aislado. | Reservar una zona para el resumen fuera de las burbujas o colocarlo debajo. Acortar el titular. Recorrer los cuatro rubros a 1152, 1280 y 1440 px y comprobar que todo el chat se lee durante la animación. |
| 06 · Descubrimiento en móvil | **Medición.** A 390 × 844, la primera pantalla muestra texto, dos botones y beneficios. El ejemplo de chat queda debajo. La demo interactiva comienza a 6868 px, unas ocho pantallas desde arriba. «Descubre cómo funciona» lleva a los pasos, no al simulador. | Probar «Atiende por WhatsApp y recibe pedidos listos para confirmar» como titular. Mantener el registro principal y añadir «Probar la demo» con enlace a `#demo`. Verificar que la prueba se alcanza con un toque desde la primera pantalla. |
| 07 · Planes y prueba | **Visual y DOM.** «Contacto» conduce a precios, «Elegir Plan» abre WhatsApp y «Empezar gratis» conduce a una prueba sin duración visible en el registro. Las preguntas frecuentes hablan de beta. | Usar «Planes» y «Consultar por WhatsApp». Explicar junto al registro la duración real, los límites y el siguiente paso al finalizar, una vez confirmados por negocio. Mantener visible el importe anual total al cambiar el ciclo. |
| 08 · Filtros de pedidos | **Código.** Con un filtro sin coincidencias se muestra «Aún no hay pedidos» y se recomienda crear uno. Si falla la primera carga también puede aparecer el vacío junto al error. | Separar carga, error con «Reintentar», lista inicial vacía y «Sin pedidos en este estado» con «Quitar filtro». Probar con un pedido pendiente, filtrar por entregados y limpiar. Simular un fallo de carga por separado. |
| 09 · Nueva cotización | **Código.** Al abrir el formulario se selecciona el primer cliente de la lista. Si falla la consulta de clientes o catálogo se sustituye por una lista vacía. Se puede confundir el destinatario o interpretar un fallo como falta de datos. | Pedir selección explícita salvo cuando se llega desde un cliente identificado. Diferenciar datos vacíos y carga fallida. Probar con dos clientes y con una consulta fallida. |
| 10 · Acceso móvil | **Visual.** La cabecera solo muestra el logo y un botón de tres puntos. «Iniciar sesión» queda oculto para usuarios recurrentes. En registro, los dos botones del ojo tienen el mismo nombre accesible. | Dejar «Entrar» visible junto al menú. Diferenciar «Mostrar contraseña» y «Mostrar confirmación» también al ocultarlas. Probar a 320 y 390 px y revisar el orden de teclado. |

## Aspectos que conviene conservar

- El registro vacío muestra un resumen, mensajes junto a cada campo y foco visible en el primer error.
- La demostración identifica los datos ficticios y permite restablecerlos. El chat permite pausar y reiniciar.
- La bandeja distingue error y vacío. El modal común gestiona Escape, contiene el foco y lo devuelve al cerrar. Son patrones útiles para el resto del panel.

## Referencias para implementación

Todas las rutas parten de `frontend/src/`.

| Hallazgos | Archivos y líneas de la versión revisada |
|---|---|
| 01 | `simple/SimpleHome.tsx:213,249–274`, `simple/destinations.ts:8`, `App.tsx:124` |
| 02, 05, 06 | `landing/LandingPage.tsx:171–215,478`, `landing/landing.css:386–404` |
| 03, 04, 10 | `pages/Login.tsx:143–154`, `pages/Register.tsx:283–289`, `landing/LandingPage.tsx:88–118` |
| 07 | `landing/LandingPage.tsx:561–599,718`, `landing/landingData.ts:396–402` |
| 08, 09 | `pages/QuotesOrders.tsx:58–88,346–375` |
| Patrones reutilizables | `pages/Inbox.tsx:217–231`, `components/Modal.tsx:33–59` |

## Validación pendiente antes del rediseño del panel

Con cuentas de prueba de dueño y agente, repetir en escritorio y móvil las tareas de entrar a Pedidos desde Inicio y el buscador, filtrar y volver, abrir una conversación sin perder la selección, preparar una cotización y localizar la configuración del agente. Registrar bloqueos, pasos innecesarios, pérdidas de contexto y elementos tapados por el teclado. Usar datos ficticios y evitar envíos a clientes. Esta revisión no certifica accesibilidad ni sustituye pruebas con usuarios.
