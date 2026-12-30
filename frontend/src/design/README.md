# Saint · Sistema de diseño

Con Vite en marcha, abre [la galería local](http://127.0.0.1:5173/design.html). Cambia de tema, edita el formulario y alterna los estados de la tabla. Los ejemplos usan los componentes de React del panel y datos locales. El archivo de entrada `design.html` es independiente del acceso y de la compilación habitual de la aplicación.

## Jerarquía visual

| Elemento | Usar | Aplicación |
|---|---|---|
| Título | `.page-head h1` | Sora de 24 a 30 px según el ancho. Un título principal por vista. |
| Sección | `.card h2` | Sora de 17 px. Agrupa campos de la misma tarea. |
| Texto | `--type-body` | Plus Jakarta Sans de 15 px. Usa `.muted` para información complementaria. |
| Acción | `Button` | Una acción principal por grupo. Usa `secondary` para alternativas y `danger` para acciones destructivas. |
| Formulario | `TextField`, `SelectField`, `TextArea`, `Switch` | Etiqueta visible, ayuda breve y error asociado al campo. |
| Estado | `StatusPill`, `Spinner`, `EmptyState`, `Alert` | Combina color con texto. Si falla la carga, ofrece una acción de recuperación. |
| Tabla | `.table-wrap > .matrix` | Permite desplazamiento horizontal local. Alinea los importes con `.numeric` en la cabecera y en las celdas. |
| Ventana | `Modal` | Reserva el pie para las acciones y devuelve el foco al cerrar. |

## Cómo extender el sistema

- `tokens.css` contiene colores, espaciado, tipografía y medidas. El tema Saint conserva el azul #0756D9 para acciones y #092B68 para títulos. Usa `--intense` con `--on-accent` para que los controles se adapten al modo nocturno.
- `components.css` define los patrones compartidos. `styles.css` importa primero la paleta y los componentes y conserva la composición de las páginas.
- Usa los pasos de espaciado de 4, 8, 12, 16, 20, 24 y 32 px. Reserva las sombras más marcadas para ventanas flotantes.
- `Gallery.tsx` y `gallery.css` solo definen los ejemplos y su composición. Las mejoras comunes pertenecen a los componentes y sus estilos compartidos.
- Antes de incorporar un patrón, comprueba foco de teclado, etiquetas largas, estados de espera, error y vacío, y vistas estrechas en los temas Saint, Grafito, Petróleo y Noche.
