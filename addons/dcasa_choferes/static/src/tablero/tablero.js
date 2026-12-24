/**
 * Envíos › Tablero de entregas (así en el origen, 2026-12-15): el kanban de siempre agrupado por columna, con una franja
 * arriba que dice de un vistazo cuántos pedidos hay en cada columna (el número grande) y cuántos van en rojo. Tocar un
 * número lleva a su columna (útil en el celular, donde las columnas se ven de a una).
 *
 * Las cuentas no piden nada al servidor: son las de los grupos que el kanban ya cargó (un solo GROUP BY).
 *
 * **Gerencia mueve tarjetas** (así en el origen, 20 dic 2026; ``models/tablero_mover.py``): en la computadora arrastra
 * una tarjeta a otra columna (mientras arrastra, las columnas donde se puede soltar se marcan en azul con lo que va a
 * pasar y las otras se apagan); en el celular o con el teclado, «Mover a…» en cada tarjeta con las mismas opciones. Lo
 * que se puede y lo que no lo dice el servidor una sola vez por página (``mover_opciones``) y lo vuelve a revisar al
 * mover (``mover``). Después de mover, el tablero se pone al día solo (sin recargar la página). A quien no es Gerencia
 * ni administrador no le sale nada de esto.
 */
import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";
import { kanbanView } from "@web/views/kanban/kanban_view";
import { KanbanController } from "@web/views/kanban/kanban_controller";
import { KanbanRenderer } from "@web/views/kanban/kanban_renderer";

const MODELO = "dcasa.chofer.tablero";
const SIN_PERMISO = { puede_mover: false, columnas: [], tabla: {} };
let movidasCargadas = null;

/** Qué se puede mover y adónde (una vez por página; con el ORM sin ligar a un componente, así lo comparten todos). */
export function cargarMovidas(orm, otraVez = false) {
    if (!movidasCargadas || otraVez) {
        movidasCargadas = orm.call(MODELO, "mover_opciones", []).catch(() => SIN_PERMISO);
    }
    return movidasCargadas;
}

/** La movida de esa tarjeta a ``destino`` según la tabla (``undefined`` si es la misma columna). */
export function movidaDe(datos, data, destino) {
    const fila = datos?.tabla?.[`${data.etapa}:${data.estado || ""}`];
    return fila ? fila[destino] : undefined;
}

/**
 * Mueve la fila ``resId`` a ``destino``: lo hace el servidor (o abre la ventana chica que pide el chofer, la nota o el
 * día) y el tablero se pone al día con ``recargar`` (también si algo falla: así la tarjeta vuelve a donde está de
 * verdad).
 */
export async function moverFila({ orm, action, notification }, resId, destino, recargar) {
    let resultado;
    try {
        resultado = await orm.call(MODELO, "mover", [[resId], destino]);
    } finally {
        await recargar();
    }
    if (resultado.accion) {
        await action.doAction(resultado.accion, { onClose: () => recargar() });
    } else if (resultado.mensaje) {
        notification.add(resultado.mensaje, { type: resultado.tipo || "info" });
    }
    return resultado;
}

export class DcasaTableroResumen extends Component {
    static template = "dcasa_choferes.TableroResumen";
    static props = { list: Object, abrirHistorial: { type: Function, optional: true } };

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        // «Choferes hoy»: quién está disponible y cuántos lleva (si falla o no hay permiso, la línea no sale).
        this.choferes = useState({ fichas: [], alerta: false, puede_asignar: false });
        onWillStart(async () => {
            try {
                Object.assign(this.choferes, await this.orm.call("dcasa.chofer", "choferes_hoy", []));
            } catch {
                // el tablero sale igual
            }
        });
    }

    /** «Asignar a mano»: las entregas que esperan, donde está «Asignar a un chofer». */
    async asignarAMano() {
        await this.actionService.doAction("dcasa_choferes.accion_entregas_esperando");
    }

    get columnas() {
        const grupos = this.props.list.groups || [];
        return grupos.map((grupo) => ({
            id: grupo.id,
            clave: grupo.value,
            nombre: grupo.displayName,
            cuantos: grupo.count,
            rojos: grupo.isFolded ? 0 : grupo.list.records.filter((r) => r.data.alerta).length,
        }));
    }

    ir(columna) {
        const destino = document.querySelector(`.o_kanban_group[data-id="${columna.id}"]`);
        if (destino) {
            destino.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "start" });
        }
    }
}

export class DcasaTableroController extends KanbanController {
    static template = "dcasa_choferes.TableroView";
    static components = { ...KanbanController.components, DcasaTableroResumen };

    setup() {
        super.setup();
        this.actionService = useService("action");
    }

    /** «Historial»: lo que ya salió del tablero, con su libro (nada se borra). */
    async abrirHistorial() {
        await this.actionService.doAction("dcasa_choferes.accion_historial_entregas");
    }
}

/** El kanban del tablero: arrastrar una tarjeta a otra columna es moverla (solo Gerencia y administradores). */
export class DcasaTableroRenderer extends KanbanRenderer {
    setup() {
        super.setup();
        this.dcMovidas = useState({ datos: null });
        this.dcServicios = {
            orm: this.env.services.orm,
            action: useService("action"),
            notification: useService("notification"),
        };
        onWillStart(async () => {
            this.dcMovidas.datos = await cargarMovidas(this.env.services.orm);
        });
    }

    get canResequenceRecords() {
        return Boolean(this.dcMovidas?.datos?.puede_mover && this.props.list.isGrouped);
    }

    get canMoveRecords() {
        return this.canResequenceRecords;
    }

    dcRegistro(dataRecordId) {
        return this.props.list.records.find((r) => r.id === dataRecordId);
    }

    dcGrupos() {
        return [...(this.rootRef.el?.querySelectorAll(".o_kanban_group[data-id]") || [])];
    }

    /** Al tomar la tarjeta: cada columna dice si se puede soltar ahí y qué pasa (o se apaga). */
    sortStart(params) {
        super.sortStart(params);
        const registro = this.dcRegistro(params.element.dataset.id);
        if (!registro) {
            return;
        }
        this.rootRef.el.classList.add("o_dcasa_arrastrando");
        for (const columna of this.dcGrupos()) {
            const grupo = this.props.list.groups.find((g) => g.id === columna.dataset.id);
            const movida = grupo && movidaDe(this.dcMovidas.datos, registro.data, grupo.value);
            columna.classList.toggle("o_dcasa_destino_origen", !movida);
            columna.classList.toggle("o_dcasa_destino_si", Boolean(movida?.accion));
            columna.classList.toggle("o_dcasa_destino_no", Boolean(movida && !movida.accion));
            columna.dataset.dcasaMovida = movida ? (movida.accion ? `Suelta aquí: ${movida.texto}` : "No se puede") : "";
        }
    }

    sortStop(params) {
        super.sortStop(params);
        this.dcLimpiar();
    }

    dcLimpiar() {
        this.rootRef.el?.classList.remove("o_dcasa_arrastrando");
        for (const columna of this.dcGrupos()) {
            columna.classList.remove("o_dcasa_destino_origen", "o_dcasa_destino_si", "o_dcasa_destino_no");
            delete columna.dataset.dcasaMovida;
        }
    }

    /** Soltar en otra columna: lo imposible dice por qué y no cambia nada; lo demás lo hace el servidor. */
    async sortRecordDrop(dataRecordId, dataGroupId, { parent }) {
        this.dcLimpiar();
        parent?.classList.remove("o_kanban_hover");
        const registro = this.dcRegistro(dataRecordId);
        const grupo = this.props.list.groups.find((g) => g.id === parent?.dataset.id);
        if (!registro || !grupo || grupo.id === dataGroupId) {
            return;
        }
        const movida = movidaDe(this.dcMovidas.datos, registro.data, grupo.value);
        if (!movida?.accion) {
            this.dcServicios.notification.add(movida?.motivo || "Este pedido no se puede mover ahí.", {
                type: "warning",
            });
            return;
        }
        this.toggleProcessing(dataRecordId, true);
        try {
            await moverFila(this.dcServicios, registro.resId, grupo.value, () => this.props.list.model.load());
        } finally {
            this.toggleProcessing(dataRecordId, false);
        }
    }
}

/** «Mover a…» en cada tarjeta (celular y teclado): las mismas opciones que arrastrar. */
export class DcasaMoverA extends Component {
    static template = "dcasa_choferes.MoverA";
    static components = { Dropdown, DropdownItem };
    static props = { ...standardWidgetProps };

    setup() {
        this.estado = useState({ datos: null });
        this.servicios = {
            orm: this.env.services.orm,
            action: useService("action"),
            notification: useService("notification"),
        };
        onWillStart(async () => {
            this.estado.datos = await cargarMovidas(this.env.services.orm);
        });
    }

    get opciones() {
        const datos = this.estado.datos;
        if (!datos?.puede_mover) {
            return [];
        }
        const data = this.props.record.data;
        return datos.columnas
            .map((columna) => ({ ...columna, movida: movidaDe(datos, data, columna.clave) }))
            .filter((op) => op.movida);
    }

    async mover(op) {
        if (!op.movida.accion) {
            this.servicios.notification.add(op.movida.motivo, { type: "warning" });
            return;
        }
        const record = this.props.record;
        await moverFila(this.servicios, record.resId, op.clave, () => record.model.load());
    }
}

registry.category("view_widgets").add("dcasa_mover_a", {
    component: DcasaMoverA,
    fieldDependencies: [
        { name: "etapa", type: "selection" },
        { name: "estado", type: "selection" },
    ],
});

export const dcasaTableroEntregas = {
    ...kanbanView,
    Controller: DcasaTableroController,
    Renderer: DcasaTableroRenderer,
};

registry.category("views").add("dcasa_tablero_entregas", dcasaTableroEntregas);
