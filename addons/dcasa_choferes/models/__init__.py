from . import chofer, evento, entrega, ajustes  # noqa: F401
from . import push, push_ganchos  # noqa: F401
# Lo que ve la gente del panel de la entrega del último pedido: en el caso de quien reparte y en la venta (solo
# lectura).
from . import entrega_visible  # noqa: F401
# «Mandar al chofer» (quien reparte o Gerencia manda el pedido listo y pagado; aviso por WhatsApp con un enlace) y su
# API para
# la pantalla de quien reparte.
from . import mandar  # noqa: F401
# El aviso por correo «su pedido va en camino» a la clienta (por la capa de ``dcasa_correo``) y su gancho en el libro.
from . import correo_en_camino, correo_ganchos  # noqa: F401
# El tablero de entregas (Envíos › Tablero de entregas): reprogramar, recibir en bodega lo devuelto, la foto del tablero
# y sus ganchos en el libro y en el cron.
from . import reprogramar, tablero, tablero_ganchos  # noqa: F401
# «Listo en bodega» y la escalera Pagado → Listo en bodega → Con el chofer → En camino → Entregado (19 dic 2026): la
# venta, «Entregado» a mano, el ajuste de las vendedoras, la dirección de la nota de entrega y el panel de «Entregas
# pendientes».
from . import logistica, logistica_panel  # noqa: F401
# Gerencia mueve una tarjeta del tablero de entregas de una columna a otra (arrastrar o «Mover a…», 20 dic 2026).
from . import tablero_mover  # noqa: F401
# Deshacer un «Entregado» marcado por error (Gerencia, así en el origen, 20 dic 2026).
from . import deshacer  # noqa: F401
# La disponibilidad mínima de los choferes y los avisos a Gerencia cuando algo se traba (23 dic 2026).
from . import disponibilidad  # noqa: F401
