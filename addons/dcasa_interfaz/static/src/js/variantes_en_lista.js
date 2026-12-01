/**
 * Productos por variante (pedido del dueño, 2026-12-01).
 *
 * La lista de Productos muestra el Stock de cada producto sumando todas sus tallas y colores: 100 unidades pueden ser
 * 99 de una talla y 1 de otra, y la lista no lo dejaba ver. Con el interruptor «Por variante» encendido (arriba, junto a
 * «Filtrar» y «Ordenar»; en el celular, en su propia fila), cada producto con dos variantes o más trae un botón con
 * cuántas tiene y se abre como una categoría: una subfila por variante con su nombre (RN, M, «Rosado, M»…), su código,
 * su precio y lo que hay de ella, debajo de las mismas columnas. Se abren una por una con ese botón, o todas a la vez
 * con «Abrir todas» / «Cerrar todas». En el celular, donde Productos se ve en tarjetas, la tarjeta se abre igual:
 * «5 Variantes» y debajo cada una con lo que hay.
 *
 * - Apagado (como nace) la pantalla es la de siempre: ni botones ni subfilas, ni una consulta de más.
 * - Es de cada persona y se guarda en sus ajustes de usuario de Odoo (`res.users.settings`), no en el navegador: lo que
 *   elige en la computadora vale también en el celular.
 * - Los números salen del servidor (`product.template.dcasa_existencias_variantes`, en dcasa_catalogo): los mismos que
 *   suma la columna Stock. Se piden para toda la página de una vez, solo con el interruptor encendido, y antes de dibujar
 *   la lista (no aparecen «de golpe» un instante después).
 * - Los productos con una sola variante, o que no controlan inventario, se ven igual que siempre.
 *
 * Solo en las listas y tarjetas de Productos (`js_class` en views/panel_views.xml) y no en las ventanas de «Buscar
 * más»: las demás pantallas no cambian.
 */
import { Component, markRaw, reactive, useEffect, useState, useSubEnv } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { formatFloat, formatMonetary } from "@web/views/fields/formatters";
import { KanbanController } from "@web/views/kanban/kanban_controller";
import { kanbanView } from "@web/views/kanban/kanban_view";
import { ListController } from "@web/views/list/list_controller";
import { ListRenderer } from "@web/views/list/list_renderer";
import { listView } from "@web/views/list/list_view";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

/** El ajuste de la persona (`res.users.settings`, en models/res_users_settings.py). */
export const AJUSTE = "dcasa_productos_variantes";
export const MODOS = Object.freeze(["no", "abiertas", "cerradas"]);

/** Qué columna de la lista muestra qué dato de la variante. Las demás columnas quedan en blanco en la subfila. */
export const COLUMNAS = Object.freeze({
    name: "nombre",
    default_code: "codigo",
    barcode: "barras",
    list_price: "precio",
    dcasa_stock: "stock",
    qty_available: "a_la_mano",
    virtual_available: "previsto",
});
const CANTIDADES = new Set(["stock", "a_la_mano", "previsto"]);

export function leerModo() {
    const modo = user.settings?.[AJUSTE];
    return MODOS.includes(modo) ? modo : "no";
}

/**
 * Se abre en variantes un producto que controla inventario y tiene dos variantes o más. Los de muestra (la lista vacía
 * de Odoo los dibuja en gris) no: no existen.
 */
export function tieneVariantes(record) {
    return (
        !record?.model?.useSampleModel &&
        Boolean(record?.data?.is_storable) &&
        (record?.data?.product_variant_count || 0) > 1
    );
}

/** Los registros que se ven, también los de los grupos abiertos si la pantalla está agrupada. */
export function registrosVisibles(lista) {
    if (!lista) {
        return [];
    }
    if (lista.isGrouped) {
        return (lista.groups || []).flatMap((grupo) => (grupo.isFolded ? [] : registrosVisibles(grupo.list)));
    }
    return lista.records || [];
}

/** Unidades como las escribe la columna Stock: sin decimales. */
export function formatoUnidades(valor) {
    return formatFloat(valor || 0, { digits: [16, 0] });
}

/** Rojo si es negativo, naranja si no queda: lo mismo que la columna Stock. */
export function claseDeCantidad(valor) {
    return valor < 0 ? "text-danger" : valor === 0 ? "text-warning" : "";
}

/**
 * El estado del interruptor y las existencias leídas, compartido por la pantalla y sus botones de arriba. Cada
 * componente lo usa con `useState(env.dcasaVariantes)`: así se vuelve a dibujar cuando cambia lo que leyó.
 */
export class VariantesDeProductos {
    constructor(orm) {
        // Una función y no el servicio: el servicio es de todo Odoo y no se marca ni se envuelve.
        this.leerDelServidor = (ids, context) =>
            orm.read("product.template", ids, ["dcasa_existencias_variantes"], { context });
        // La lista o las tarjetas que se ven ahora (la pone el controlador).
        this.raiz = () => null;
        // modo: «no» (como siempre), «abiertas» o «cerradas» (cómo nacen los productos al encender o al cambiar de
        // página). cambiadas: los que la persona abrió o cerró a mano, al revés de como nacen.
        this.estado = reactive({ modo: leerModo(), filas: {}, cambiadas: {} });
        this.pedidas = markRaw(new Set());
        this.porPedir = markRaw(new Map());
    }

    get activo() {
        return this.estado.modo !== "no";
    }

    get abiertasPorDefecto() {
        return this.estado.modo === "abiertas";
    }

    abierta(id) {
        return this.activo && this.abiertasPorDefecto !== Boolean(this.estado.cambiadas[id]);
    }

    filas(id) {
        return this.estado.filas[id];
    }

    alternar(id) {
        if (this.estado.cambiadas[id]) {
            delete this.estado.cambiadas[id];
        } else {
            this.estado.cambiadas[id] = true;
        }
    }

    /** El interruptor. Al encender, los productos nacen abiertos y se leen los de la página (a la vez que se guarda). */
    async encender(encendido) {
        const guardar = this.poner(encendido ? "abiertas" : "no");
        await Promise.all([guardar, encendido ? this.cargar(this.raiz(), { todo: true }) : null]);
    }

    /** «Abrir todas» o «Cerrar todas»: también las de las páginas que se vean después. */
    async todas(abrir) {
        await this.poner(abrir ? "abiertas" : "cerradas");
    }

    async poner(modo) {
        this.estado.modo = modo;
        this.estado.cambiadas = {};
        try {
            await user.setUserSettings(AJUSTE, modo);
        } catch {
            // Sin conexión o sin permiso: vale en esta pantalla aunque no quede guardado.
        }
    }

    /**
     * Lee las existencias por variante de los productos que se ven. `todo`: también los que ya se habían leído (la
     * lista se volvió a cargar y los números pudieron cambiar). Una sola lectura para todos.
     */
    async cargar(lista, { todo = false } = {}) {
        if (!this.activo || !lista || lista.model?.orm?.isSample || lista.model?.useSampleModel) {
            return;
        }
        const ids = registrosVisibles(lista)
            .filter(tieneVariantes)
            .map((record) => record.resId)
            .filter((id) => id && (todo || (!(id in this.estado.filas) && !this.pedidas.has(id))));
        await this.leer(ids, lista.context);
    }

    /** Lo pide una tarjeta o una fila que se acaba de ver: se junta con las demás y sale una sola lectura. */
    pedir(record) {
        const id = record?.resId;
        if (!this.activo || !id || id in this.estado.filas || this.pedidas.has(id) || record.model?.useSampleModel) {
            return;
        }
        const yaProgramado = this.porPedir.size > 0;
        this.porPedir.set(id, record.context);
        if (!yaProgramado) {
            Promise.resolve().then(() => {
                const pedidos = [...this.porPedir.entries()];
                this.porPedir.clear();
                return this.leer(pedidos.map(([id]) => id), pedidos[0]?.[1]);
            });
        }
    }

    async leer(ids, context) {
        if (!ids.length) {
            return;
        }
        for (const id of ids) {
            this.pedidas.add(id);
        }
        let leidos;
        try {
            leidos = await this.leerDelServidor(ids, context);
        } catch (error) {
            // Sin conexión o un error del servidor: la lista sigue como siempre (sin subfilas) y se vuelve a pedir en
            // la próxima carga. Nunca deja la pantalla de Productos sin abrir.
            for (const id of ids) {
                this.pedidas.delete(id);
            }
            console.warn("No se pudieron leer las existencias por variante", error);
            return;
        }
        for (const leido of leidos) {
            this.estado.filas[leido.id] = leido.dcasa_existencias_variantes || [];
        }
    }
}

/** Lo común a la lista y a las tarjetas: el estado para la pantalla y la lectura antes de dibujarla. */
function prepararVariantes(controlador, orm) {
    if (controlador.env.inDialog) {
        return null;
    }
    const variantes = new VariantesDeProductos(orm);
    useSubEnv({ dcasaVariantes: variantes });
    return variantes;
}

function conLectura(params, variantes) {
    if (!variantes) {
        return params;
    }
    // Antes de dibujar (al abrir, buscar, filtrar, ordenar o cambiar de página): las subfilas no aparecen de golpe.
    const previo = params.hooks?.onRootLoaded;
    params.hooks = {
        ...params.hooks,
        onRootLoaded: async (root) => {
            await previo?.(root);
            await variantes.cargar(root, { todo: true });
        },
    };
    return params;
}

// ------------------------------------------------------------------------------------------------- la lista

export class DcasaProductosListController extends ListController {
    setup() {
        this.dcasaVariantes = prepararVariantes(this, useService("orm"));
        super.setup();
        if (this.dcasaVariantes) {
            this.dcasaVariantes.raiz = () => this.model.root;
        }
    }

    get modelParams() {
        return conLectura(super.modelParams, this.dcasaVariantes);
    }
}

export class DcasaProductosListRenderer extends ListRenderer {
    static recordRowTemplate = "dcasa_interfaz.ProductoConVariantes";

    setup() {
        super.setup();
        this.variantes = this.env.dcasaVariantes ? useState(this.env.dcasaVariantes) : null;
        if (this.variantes) {
            // Lo que se ve sin leer todavía (un grupo que se acaba de abrir): una lectura después de dibujar.
            useEffect(() => {
                if (this.variantes.activo) {
                    this.variantes.cargar(this.props.list);
                }
            });
        }
    }

    /** ¿Esta fila lleva el botón de variantes? */
    conVariantes(record) {
        return Boolean(this.variantes?.activo) && tieneVariantes(record);
    }

    variantesAbiertas(record) {
        return this.conVariantes(record) && this.variantes.abierta(record.resId);
    }

    /** Las subfilas de un producto abierto ([] mientras se leen). */
    filasDeVariantes(record) {
        return (this.variantesAbiertas(record) && this.variantes.filas(record.resId)) || [];
    }

    etiquetaBotonVariantes(record) {
        const cuantas = record.data.product_variant_count;
        const nombre = record.data.name || "";
        return this.variantes.abierta(record.resId)
            ? `Cerrar las ${cuantas} variantes de ${nombre}`
            : `Ver las ${cuantas} variantes de ${nombre}`;
    }

    alternarVariantes(record) {
        this.variantes.alternar(record.resId);
    }

    /** Enter o espacio sobre el botón lo abren o lo cierran, sin que la lista abra el producto. */
    teclaBotonVariantes(ev) {
        if (["Enter", " "].includes(ev.key)) {
            ev.stopPropagation();
        }
    }

    /** Un toque en una subfila abre el producto, como su fila (salvo que se estén marcando filas). */
    abrirDesdeVariante(record) {
        if (this.props.list.selection?.length) {
            return;
        }
        this.props.openRecord(record);
    }

    /** El texto y las clases de la celda de una subfila, según su columna. */
    celdaDeVariante(column, variante, record) {
        const clave = column.type === "field" ? COLUMNAS[column.name] : null;
        const clases = ["o_dcasa_variante_celda"];
        if (!clave || column.name === "name" || !(clave in variante)) {
            return { texto: "", clase: clases.join(" ") };
        }
        const valor = variante[clave];
        let texto = valor || "";
        if (CANTIDADES.has(clave)) {
            const digitos = this.fields[column.name]?.digits;
            texto = clave === "stock" ? formatoUnidades(valor) : formatFloat(valor || 0, { digits: digitos });
            clases.push("o_list_number", "fw-bold", claseDeCantidad(valor));
        } else if (clave === "precio") {
            texto = formatMonetary(valor, { currencyId: record.data.currency_id?.id });
            clases.push("o_list_number");
        } else {
            clases.push("text-truncate");
        }
        return { texto, clase: clases.join(" ") };
    }

    formatoUnidades(valor) {
        return formatoUnidades(valor);
    }

    claseDeCantidad(valor) {
        return claseDeCantidad(valor);
    }
}

export const dcasaProductosLista = {
    ...listView,
    Controller: DcasaProductosListController,
    Renderer: DcasaProductosListRenderer,
};

registry.category("views").add("dcasa_productos_lista", dcasaProductosLista);

// ------------------------------------------------------------------------------------------------- las tarjetas

export class DcasaProductosKanbanController extends KanbanController {
    setup() {
        this.dcasaVariantes = prepararVariantes(this, useService("orm"));
        super.setup();
        if (this.dcasaVariantes) {
            this.dcasaVariantes.raiz = () => this.model.root;
        }
    }

    get modelParams() {
        return conLectura(super.modelParams, this.dcasaVariantes);
    }
}

export const dcasaProductosKanban = {
    ...kanbanView,
    Controller: DcasaProductosKanbanController,
};

registry.category("views").add("dcasa_productos_kanban", dcasaProductosKanban);

/**
 * En la tarjeta, donde Odoo escribe «3 Variantes». Apagado: eso mismo, igual que siempre. Encendido: un botón
 * «3 variantes» que abre debajo cada variante con lo que hay de ella (y su código).
 */
export class DcasaVariantesTarjeta extends Component {
    static template = "dcasa_interfaz.VariantesTarjeta";
    static props = { ...standardWidgetProps };

    setup() {
        this.variantes = this.env.dcasaVariantes ? useState(this.env.dcasaVariantes) : null;
        if (this.variantes) {
            useEffect(
                (activo) => {
                    if (activo && tieneVariantes(this.props.record)) {
                        this.variantes.pedir(this.props.record);
                    }
                },
                () => [this.variantes.activo, this.props.record.resId]
            );
        }
    }

    get cuantas() {
        return this.props.record.data.product_variant_count || 0;
    }

    get conBoton() {
        return Boolean(this.variantes?.activo) && tieneVariantes(this.props.record);
    }

    get abierta() {
        return this.conBoton && this.variantes.abierta(this.props.record.resId);
    }

    get filas() {
        return (this.abierta && this.variantes.filas(this.props.record.resId)) || [];
    }

    get etiqueta() {
        const nombre = this.props.record.data.name || "";
        return this.abierta
            ? `Cerrar las ${this.cuantas} variantes de ${nombre}`
            : `Ver las ${this.cuantas} variantes de ${nombre}`;
    }

    alternar() {
        this.variantes.alternar(this.props.record.resId);
    }

    formatoUnidades(valor) {
        return formatoUnidades(valor);
    }

    claseDeCantidad(valor) {
        return claseDeCantidad(valor);
    }
}

registry.category("view_widgets").add("dcasa_variantes_tarjeta", {
    component: DcasaVariantesTarjeta,
    fieldDependencies: [
        { name: "product_variant_count", type: "integer" },
        { name: "is_storable", type: "boolean" },
        { name: "name", type: "char" },
    ],
});
