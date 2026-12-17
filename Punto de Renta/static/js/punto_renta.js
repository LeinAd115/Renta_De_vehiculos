// Pantalla de venta: catálogo, ticket y cobro

const MINUTOS_GRACIA = 3;
const TIEMPOS_RAPIDOS = [15, 30, 45, 60];
const MINUTOS_DEFECTO = 30;

let catalogo = (window.CATALOGO || []).map(a => ({
    numero: a.numero_articulo,
    categoria: a.categoria,
    costo: parseFloat(a.costo_por_minuto),
    bateria: a.aplica_bateria ? (a.minutos_bateria_restante || 0) : null,
}));
let carrito = [];
let filtroCategoria = 'Todas';

const $ = (id) => document.getElementById(id);
const escapar = (txt) => String(txt).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// ── Catálogo ──────────────────────────────────────────────────────────────────

function claseBateria(min) {
    if (min < 20) return 'low';
    if (min < 40) return 'mid';
    return '';
}

function htmlBateria(min) {
    if (min === null) return '<span class="battery"><i class="bi bi-lightning-charge text-secondary"></i>Sin batería</span>';
    const pct = Math.min(100, Math.round(min / 120 * 100));
    return `<span class="battery ${claseBateria(min)}"><span class="battery-bar"><span style="width:${pct}%"></span></span>${min} min</span>`;
}

function renderFiltros() {
    const conteo = {};
    catalogo.forEach(a => { conteo[a.categoria] = (conteo[a.categoria] || 0) + 1; });
    const categorias = ['Todas', ...Object.keys(conteo)];
    if (!categorias.includes(filtroCategoria)) filtroCategoria = 'Todas';
    $('filtros').innerHTML = categorias.map(c => `
        <button type="button" class="filter-chip ${c === filtroCategoria ? 'active' : ''}" data-cat="${escapar(c)}">
            ${escapar(c)}<span class="count">${c === 'Todas' ? catalogo.length : conteo[c]}</span>
        </button>`).join('');
}

function articulosFiltrados() {
    const q = $('buscar').value.trim().toLowerCase();
    return catalogo.filter(a =>
        (filtroCategoria === 'Todas' || a.categoria === filtroCategoria) &&
        (!q || a.numero.toLowerCase().includes(q) || a.categoria.toLowerCase().includes(q)));
}

function renderCatalogo() {
    const lista = articulosFiltrados();
    const enCarrito = new Set(carrito.map(i => i.numero));
    $('catalogo').innerHTML = lista.map(a => `
        <button type="button" class="item-card ${enCarrito.has(a.numero) ? 'in-cart' : ''}" data-numero="${escapar(a.numero)}">
            <span class="cat">${escapar(a.categoria)}</span>
            <span class="code">${escapar(a.numero)}</span>
            <span class="price">${PR.dinero(a.costo)} <small>/ min</small></span>
            ${htmlBateria(a.bateria)}
        </button>`).join('');

    const vacio = lista.length === 0;
    $('catalogoVacio').classList.toggle('d-none', !vacio);
    $('catalogoVacioTexto').textContent = catalogo.length === 0
        ? 'Todos están rentados, guardados o fuera de servicio.'
        : 'Ningún vehículo coincide con la búsqueda.';
}

// ── Ticket ────────────────────────────────────────────────────────────────────

function agregar(numero) {
    const art = catalogo.find(a => a.numero.toLowerCase() === numero.toLowerCase());
    if (!art) {
        PR.aviso(`El artículo "${numero}" no está disponible.`, 'warning');
        return;
    }
    if (carrito.some(i => i.numero === art.numero)) {
        quitar(art.numero);
        return;
    }
    const tope = art.bateria === null ? 600 : art.bateria;
    if (tope <= 0) {
        PR.aviso(`El artículo ${art.numero} no tiene batería.`, 'warning');
        return;
    }
    carrito.push({ ...art, minutos: Math.min(MINUTOS_DEFECTO, tope) });
    actualizar();
}

function quitar(numero) {
    carrito = carrito.filter(i => i.numero !== numero);
    actualizar();
}

function fijarMinutos(numero, minutos) {
    const item = carrito.find(i => i.numero === numero);
    if (!item) return;
    const tope = item.bateria === null ? 600 : item.bateria;
    minutos = parseInt(minutos, 10);
    if (isNaN(minutos) || minutos < 1) minutos = 1;
    if (minutos > tope) {
        minutos = tope;
        PR.aviso(`${item.numero}: la batería solo alcanza para ${tope} min.`, 'warning');
    }
    item.minutos = minutos;
    actualizar();
}

const total = () => carrito.reduce((s, i) => s + i.costo * i.minutos, 0);

function renderTicket() {
    if (carrito.length === 0) {
        $('ticketItems').innerHTML = `
            <div class="empty-state py-5">
                <i class="bi bi-cart"></i>
                <h3>Sin artículos</h3>
                <p class="small mb-0">Toca un vehículo del catálogo para agregarlo.</p>
            </div>`;
        return;
    }
    $('ticketItems').innerHTML = carrito.map(i => `
        <div class="ticket-item" data-numero="${escapar(i.numero)}">
            <div class="top">
                <div>
                    <div class="code">${escapar(i.numero)}</div>
                    <div class="meta">${escapar(i.categoria)} · ${PR.dinero(i.costo)}/min${i.bateria !== null ? ` · batería ${i.bateria} min` : ''}</div>
                </div>
                <div class="d-flex align-items-center gap-2">
                    <span class="subtotal num">${PR.dinero(i.costo * i.minutos)}</span>
                    <button type="button" class="remove" data-accion="quitar" aria-label="Quitar"><i class="bi bi-x-circle-fill"></i></button>
                </div>
            </div>
            <div class="time-row">
                <div class="stepper">
                    <button type="button" data-accion="menos" aria-label="Menos 5 minutos"><i class="bi bi-dash"></i></button>
                    <input type="number" min="1" value="${i.minutos}" data-accion="minutos" class="num" aria-label="Minutos">
                    <button type="button" data-accion="mas" aria-label="Más 5 minutos"><i class="bi bi-plus"></i></button>
                </div>
                <span class="small text-secondary me-1">min</span>
                ${TIEMPOS_RAPIDOS.map(t => `<button type="button" class="quick ${i.minutos === t ? 'active' : ''}" data-accion="rapido" data-min="${t}"
                    ${i.bateria !== null && t > i.bateria ? 'disabled' : ''}>${t}</button>`).join('')}
            </div>
        </div>`).join('');
}

function renderCobro() {
    const t = total();
    const pago = parseFloat($('pago').value);
    $('total').textContent = PR.dinero(t);
    const minutos = carrito.reduce((s, i) => s + i.minutos, 0);
    $('resumenItems').textContent = carrito.length ? `(${carrito.length} art. · ${minutos} min)` : '';

    const box = $('cambioBox');
    box.classList.remove('ok', 'short');
    if (carrito.length === 0 || isNaN(pago)) {
        $('cambioLabel').textContent = 'Cambio';
        $('cambio').textContent = '$0.00';
    } else if (pago >= t) {
        box.classList.add('ok');
        $('cambioLabel').textContent = 'Cambio';
        $('cambio').textContent = PR.dinero(pago - t);
    } else {
        box.classList.add('short');
        $('cambioLabel').textContent = 'Falta';
        $('cambio').textContent = PR.dinero(t - pago);
    }
    $('btnCobrar').disabled = carrito.length === 0 || isNaN(pago) || pago < t;
}

// En el celular el ticket queda debajo del catálogo: un botón fijo muestra el total y lleva a cobrar
function renderBarraMovil() {
    const barra = $('barraMovil');
    const ticketVisible = $('ticket').getBoundingClientRect().top < window.innerHeight - 120;
    const mostrar = carrito.length > 0 && !ticketVisible;
    barra.hidden = !mostrar;
    document.body.classList.toggle('has-mobile-cart', mostrar);
    $('barraMovilTexto').textContent = `Ver venta (${carrito.length})`;
    $('barraMovilTotal').textContent = PR.dinero(total());
}

function actualizar() {
    renderCatalogo();
    renderTicket();
    renderCobro();
    renderBarraMovil();
}

// ── Cobro ─────────────────────────────────────────────────────────────────────

async function cobrar() {
    const btn = $('btnCobrar');
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Procesando...';

    const pago = parseFloat($('pago').value);
    const vendidos = carrito.map(i => ({ ...i }));
    const res = await PR.postJSON(window.URL_RENTA, {
        articulos: vendidos.map(i => ({ numero_articulo: i.numero, minutos: i.minutos })),
        monto_pagado: pago,
    });

    btn.innerHTML = '<i class="bi bi-cash-stack me-2"></i>Cobrar';
    if (!res.success) {
        PR.aviso(res.error || 'No se pudo registrar la renta.', 'danger');
        renderCobro();
        return;
    }

    mostrarComprobante(res.data, vendidos);
    const rentados = new Set(vendidos.map(i => i.numero));
    catalogo = catalogo.filter(a => !rentados.has(a.numero));
    carrito = [];
    $('pago').value = '';
    renderFiltros();
    actualizar();
}

function mostrarComprobante(datos, items) {
    const ahora = new Date();
    const hora = (d) => d.toLocaleTimeString('es-MX', { hour: '2-digit', minute: '2-digit' });
    $('comprobante').innerHTML = `
        <div class="text-center fw-bold">LOS AMISTOSOS</div>
        <div class="text-center small">Renta de vehículos · Lázaro Cárdenas, Mich.</div>
        <div class="text-center small">Renta #${datos.renta_id} · ${ahora.toLocaleDateString('es-MX')} ${hora(ahora)}</div>
        <div class="text-center small">Atendió: ${escapar(window.CAJERO)}</div>
        <hr>
        ${items.map(i => `
            <div class="line"><span>${escapar(i.numero)} · ${i.minutos} min</span><span>${PR.dinero(i.costo * i.minutos)}</span></div>
            <div class="small text-secondary mb-1">Entregar antes de las ${hora(new Date(ahora.getTime() + (i.minutos + MINUTOS_GRACIA) * 60000))}</div>
        `).join('')}
        <hr>
        <div class="line big"><span>TOTAL</span><span>${PR.dinero(datos.total)}</span></div>
        <div class="line"><span>Pagó</span><span>${PR.dinero(datos.pagado)}</span></div>
        <div class="line big"><span>CAMBIO</span><span>${PR.dinero(datos.cambio)}</span></div>
        <hr>
        <div class="text-center small">Incluye ${MINUTOS_GRACIA} min de tolerancia.<br>El tiempo excedido se cobra por minuto.</div>`;
    bootstrap.Modal.getOrCreateInstance($('modalComprobante')).show();
}

// ── Eventos ───────────────────────────────────────────────────────────────────

$('catalogo').addEventListener('click', (e) => {
    const card = e.target.closest('.item-card');
    if (card) agregar(card.dataset.numero);
});

$('filtros').addEventListener('click', (e) => {
    const chip = e.target.closest('.filter-chip');
    if (!chip) return;
    filtroCategoria = chip.dataset.cat;
    renderFiltros();
    renderCatalogo();
});

$('buscar').addEventListener('input', renderCatalogo);
$('buscar').addEventListener('keydown', (e) => {
    if (e.key !== 'Enter') return;
    e.preventDefault();
    const q = e.target.value.trim();
    if (!q) return;
    const exacto = catalogo.find(a => a.numero.toLowerCase() === q.toLowerCase());
    const lista = articulosFiltrados();
    if (exacto) agregar(exacto.numero);
    else if (lista.length === 1) agregar(lista[0].numero);
    else { PR.aviso(`No hay un vehículo disponible con el número "${q}".`, 'warning'); return; }
    e.target.value = '';
    renderCatalogo();
});

$('ticketItems').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-accion]');
    const fila = e.target.closest('.ticket-item');
    if (!btn || !fila) return;
    const numero = fila.dataset.numero;
    const item = carrito.find(i => i.numero === numero);
    switch (btn.dataset.accion) {
        case 'quitar': quitar(numero); break;
        case 'menos': fijarMinutos(numero, item.minutos - 5); break;
        case 'mas': fijarMinutos(numero, item.minutos + 5); break;
        case 'rapido': fijarMinutos(numero, btn.dataset.min); break;
    }
});

$('ticketItems').addEventListener('change', (e) => {
    if (e.target.dataset.accion === 'minutos') fijarMinutos(e.target.closest('.ticket-item').dataset.numero, e.target.value);
});

$('billetes').addEventListener('click', (e) => {
    const btn = e.target.closest('button');
    if (!btn) return;
    $('pago').value = btn.dataset.exacto ? total().toFixed(2) : btn.dataset.monto;
    renderCobro();
});

$('pago').addEventListener('input', renderCobro);
$('pago').addEventListener('keydown', (e) => { if (e.key === 'Enter' && !$('btnCobrar').disabled) cobrar(); });
$('btnCobrar').addEventListener('click', cobrar);
$('btnLimpiar').addEventListener('click', () => { carrito = []; $('pago').value = ''; actualizar(); });

$('barraMovil').addEventListener('click', () => {
    $('ticket').scrollIntoView({ behavior: 'smooth', block: 'start' });
});
window.addEventListener('scroll', renderBarraMovil, { passive: true });
window.addEventListener('resize', renderBarraMovil);

$('btnImprimir').addEventListener('click', () => {
    document.body.classList.add('printing-receipt');
    window.print();
    document.body.classList.remove('printing-receipt');
});

document.addEventListener('keydown', (e) => {
    if (e.key === 'F2') { e.preventDefault(); $('buscar').focus(); }
    if (e.key === 'F4') { e.preventDefault(); $('pago').focus(); }
});

const esTactil = window.matchMedia('(hover: none)').matches;
$('modalComprobante').addEventListener('hidden.bs.modal', () => { if (!esTactil) $('buscar').focus(); });
if (!esTactil) $('buscar').focus();

renderFiltros();
actualizar();
