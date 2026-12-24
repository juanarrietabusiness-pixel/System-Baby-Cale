# Núcleo: registro de herramientas, política, auditoría, proveedores de IA y conversación.
from . import registro, agentes, politica, accion, uso, proveedores, conversacion, ajustes, telegram, importacion, voz
# Herramientas por área (cada archivo agrega métodos @herramienta a brian.herramientas).
from . import herramientas_generales, herramientas_ventas, herramientas_catalogo, \
    herramientas_contabilidad, herramientas_clientes, herramientas_usuarios, herramientas_importacion, \
    herramientas_fe, herramientas_operacion, herramientas_vendedores, herramientas_guia, herramientas_estadisticas, \
    herramientas_bodega_nomina, \
    herramientas_combos, herramientas_kits, \
    herramientas_decisiones
# Brian al día (2026-11-06): las pantallas propias, Sofía y Meta (módulos que dcasa_brian no exige).
from . import herramientas_pantallas, herramientas_asistentes, herramientas_meta
# La marca del panel (2026-11-18, Ajustes › Marca del panel de dcasa_interfaz).
from . import herramientas_marca
# Archivar y unir fichas de clientes, con confirmación (2026-12-02).
from . import herramientas_fichas
# Agentes de IA por el MCP: pausar y reanudar (ver docs/AGENTES_IA.md).
from . import herramientas_agentes
# Pantalla «Agentes de IA»: crear, ver y quitar agentes y sus llaves (2026-12-06).
from . import agente_ia, agente_ia_asistentes
# Las llaves de API de un agente de IA: solo con alcance «brian» (no sirven en /json/2, xmlrpc ni call_kw).
from . import apikeys
# El Yappy Comercial de la empresa en los PDF y los correos de pago (lote del jefe, 1.9, 2026-12-04).
from . import herramientas_yappy
# «Conciliar solo»: la conciliación automática con interruptor (pedido del dueño, 2026-12-14).
from . import herramientas_conciliacion_auto
# La IA de Brian por el MCP: verla y cambiarla (Meta retiró los «contributor», 2026-12-16).
from . import herramientas_ia
# Choferes («Mis entregas», dcasa_choferes): quién lleva qué pedido y por qué algo no se entregó (solo lectura).
from . import herramientas_choferes
