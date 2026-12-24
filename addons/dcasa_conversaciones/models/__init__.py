# Piezas puras (sin base de datos): horario, celulares, adjuntos, vista pública y reglas de Socios para clientes.
from . import crm_reglas, horario, celulares, adjuntos, publico, reglas_clientes, conocimiento_texto, tienda, firma
from . import transaccion, panel_calculos, avisos_texto
# Modelos.
from . import ajustes, cliente_worker, etiquetas, conversacion, mensaje, mensaje_parte, res_partner, res_users
from . import ir_attachment
from . import conocimiento, pregunta_responder, presencia, crm_lead
from . import reparto, conversacion_reparto
# Los textos de los avisos por Telegram y «de noche nadie recibe clientes» (2026-11-13).
from . import conversacion_avisos, conversacion_noche, conversacion_archivos
from . import conversacion_panel, conversacion_panel_extra, conversacion_panel_catalogo
from . import cliente_worker_panel, panel_juan, panel_reparto, telegram_consola
# Comentarios de Instagram y Facebook que atendió Juan (2026-11-12).
from . import comentario
# «Costos de IA»: anotar que Meta ya cobró y ver lo consumido desde el último pago (2026-11-12).
from . import pagos_ia
# Herramientas de Juan en el registro de Brian.
from . import brian_juan, herramientas_juan, herramientas_juan_cotizacion, herramientas_juan_envios, herramientas_crm
from . import herramientas_envio_corregimiento
# Los kits armables para Juan (dcasa_catalogo, models/kit.py; 2026-12-14).
from . import herramientas_juan_kits
from . import herramientas_juan_tallas
# Los productos «Combo» de Odoo para Caleb: verlos, ofrecerlos y cotizarlos con la talla (plan del 2026-12-17).
from . import herramientas_juan_combos
# La foto y el video de un producto desde un enlace, por Brian y el MCP; Caleb manda el video (2026-12-17).
from . import herramientas_medios_producto
from . import brian_voz
# Cerrar la venta por el chat: el enlace de pago de Yappy y el total de la cotización (decisión del dueño, 2026-12-02).
from . import herramientas_juan_pago
# La IA de Caleb (principal y respaldo) por Brian y el MCP: Meta retira los «contributor»; Muse Ember (2026-12-14).
from . import herramientas_juan_ia
# UN recordatorio de pago después de darle el enlace (decisión del dueño, 2026-12-02).
from . import recordatorio_pago
# El origen «Chatbot» de las cotizaciones de Juan (y de sus facturas).
from . import sale_origen
# El último aviso antes de cancelar y los pedidos para la quincena (pedido del jefe, 2026-12-04, 1.8 y 3.6).
from . import cierre_cotizacion
# «Compro otro día»: se anota y ese día se le escribe una vez (pedido del dueño, 2026-12-23).
from . import conversacion_otro_dia
# Brian lee el Resumen, el Reparto y las cotizaciones que vencen solas (2026-11-06).
from . import herramientas_conversaciones
# Brian ve cómo está Instagram del asistente y lo enciende o apaga con confirmación (2026-12).
from . import herramientas_instagram
# Quincena y cancelación de las cotizaciones del asistente por herramienta (pedido del jefe, 2026-12-04).
from . import herramientas_cierre
# El envío siempre en la cotización, el envío por agencia y el pago con tarjeta (pedido del jefe, 2026-12-04 y 08).
from . import herramientas_cierre_envio
# Una cotización por pedido y nada se cobra sin que la clienta lo confirme (el dueño, 2026-12-24).
from . import cobro_del_pedido
# Brian/MCP carga los contactos del CRM viejo sin duplicar (2026-12-02).
from . import herramientas_importar_contactos
# «Volver a pedir»: el asistente le escribe a quien compró, a los 20 días del pago (2026-12-02).
from . import recompra, herramientas_recompra
# Brian/MCP apaga, prende y ajusta los seguimientos a quien no volvió a escribir (2026-12-17).
from . import herramientas_seguimiento
from . import herramientas_pausa
# Brian/MCP lee y mantiene el Conocimiento del bot, como la pantalla (solo Gerencia, 2026-12-04).
from . import herramientas_conocimiento
# El historial del sistema anterior en la ficha: Caleb y Brian lo leen; se carga por Brian/MCP (2026-12-07).
from . import historial_previo, herramientas_importar_historial
# Lo que un agente de IA nunca hace en las conversaciones: escribirle a quien pidió «No contactar» (2026-12-07).
from . import agentes_ia
# Los agentes de IA leen, contestan y gestionan las conversaciones por el MCP, con la guardia de salida (2026-12-07).
from . import cliente_worker_revisar, brian_conversaciones
# Lo que el asistente no resolvió solo (lista, avisos a Gerencia) y contestarle a la clienta por Brian (2026-12-04).
from . import preguntas_equipo, herramientas_preguntas
# El horario de la tienda en el sitio (Visítanos y el pie), de estos mismos ajustes (2026-11-13).
from . import horario_sitio
# «Facturar en un toque»: validar el pago de un comprobante desde el aviso, Brian y el MCP (el jefe, 2026-12-04).
from . import pago_validacion, herramientas_pago_validacion, comprobante_whatsapp
# «Pagos por validar» en el Inicio: los mismos comprobantes, a un toque (2026-12-23).
from . import pago_inicio
# Las casillas de los mensajes que el asistente manda solo (el comprobante aquí; el mapa, en dcasa_ubicacion) y sus
# herramientas de Brian y el MCP (el dueño, 2026-12-11 y 2026-12-14).
from . import mensajes_automaticos
# Telegram con botones: el menú fijo de abajo del chat (Lote B, el dueño, 2026-12-09).
from . import telegram_menu
# Solo para el entorno de prueba.
