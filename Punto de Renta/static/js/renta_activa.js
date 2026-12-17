// Rentas activas: cuenta regresiva por tarjeta, filtros y modal para agregar tiempo

const AVISO_POR_VENCER = 5 * 60;   // segundos
const RECARGA_AUTOMATICA = 60000;  // ms

const cargadoEn = Date.now();
const tarjetas = [...document.querySelectorAll('.rent-card')];
let filtro = 'todas';

// Los segundos restantes vienen del servidor; se descuentan con el reloj local
// para no depender de que la hora de la computadora coincida con la de MySQL.
function estadoTarjeta(card) {
    const transcurrido = (Date.now() - cargadoEn) / 1000;
    const pausada = card.dataset.estado === 'PAUSADA';
    const restante = Number(card.dataset.restantes) - (pausada ? 0 : transcurrido);
    if (pausada) return { clase: 'paused', restante };
    if (restante <= 0) return { clase: 'late', restante };
    if (restante <= AVISO_POR_VENCER) return { clase: 'ending', restante };
    return { clase: 'ok', restante };
}

function actualizar() {
    const cuentas = { todas: tarjetas.length, ok: 0, ending: 0, late: 0, paused: 0 };

    tarjetas.forEach(card => {
        const { clase, restante } = estadoTarjeta(card);
        cuentas[clase]++;
        card.classList.remove('ok', 'ending', 'late', 'paused');
        card.classList.add(clase);

        const contador = card.querySelector('[data-rol="contador"]');
        const etiqueta = card.querySelector('[data-rol="etiqueta"]');
        const barra = card.querySelector('[data-rol="barra"]');
        const total = Number(card.dataset.total) || 1;

        if (clase === 'late') {
            etiqueta.textContent = 'Tiempo excedido';
            contador.textContent = '+' + PR.duracion(-restante);
            barra.style.width = '100%';
        } else {
            etiqueta.textContent = clase === 'paused' ? 'En pausa · restante' : 'Tiempo restante';
            contador.textContent = PR.duracion(restante);
            barra.style.width = Math.min(100, Math.max(0, (1 - restante / total) * 100)) + '%';
        }

        card.hidden = !(filtro === 'todas' || filtro === clase);
    });

    document.querySelectorAll('[data-cuenta]').forEach(el => { el.textContent = cuentas[el.dataset.cuenta]; });
    const vacio = document.getElementById('filtroVacio');
    if (vacio) vacio.classList.toggle('d-none', filtro === 'todas' || cuentas[filtro] > 0);
}

document.getElementById('filtros')?.addEventListener('click', (e) => {
    const pill = e.target.closest('.stat-pill');
    if (!pill) return;
    filtro = pill.dataset.filtro;
    document.querySelectorAll('.stat-pill').forEach(p => p.classList.toggle('active', p === pill));
    actualizar();
});

actualizar();
setInterval(actualizar, 1000);

// Recarga para ver rentas nuevas, salvo que haya un modal abierto o el usuario esté escribiendo
setInterval(() => {
    if (!document.querySelector('.modal.show') && !['INPUT', 'SELECT'].includes(document.activeElement?.tagName)) {
        location.reload();
    }
}, RECARGA_AUTOMATICA);

// ── Agregar tiempo ────────────────────────────────────────────────────────────

const modalExt = document.getElementById('modalExtender');
if (modalExt) {
    const $ = (id) => document.getElementById(id);
    let costo = 0;
    let bateria = null;

    const recalcular = () => {
        const min = parseInt($('extMinutos').value, 10) || 0;
        const cargo = costo * min;
        const pago = parseFloat($('extPago').value);
        $('extCosto').textContent = PR.dinero(cargo);
        document.querySelectorAll('#extRapidos .quick').forEach(b => b.classList.toggle('active', Number(b.dataset.min) === min));

        const sinBateria = bateria !== null && min > bateria;
        $('extBateria').textContent = bateria === null ? '' :
            (sinBateria ? `La batería solo alcanza para ${bateria} min más.` : `Batería disponible: ${bateria} min.`);
        $('extBateria').classList.toggle('text-danger', sinBateria);

        const box = $('extCambioBox');
        box.classList.remove('ok', 'short');
        if (isNaN(pago)) {
            $('extCambioLabel').textContent = 'Cambio';
            $('extCambio').textContent = '$0.00';
        } else if (pago >= cargo) {
            box.classList.add('ok');
            $('extCambioLabel').textContent = 'Cambio';
            $('extCambio').textContent = PR.dinero(pago - cargo);
        } else {
            box.classList.add('short');
            $('extCambioLabel').textContent = 'Falta';
            $('extCambio').textContent = PR.dinero(cargo - pago);
        }
        $('extCobrar').disabled = min < 1 || sinBateria || isNaN(pago) || pago < cargo;
    };

    document.querySelectorAll('[data-extender]').forEach(btn => btn.addEventListener('click', () => {
        $('formExtender').action = btn.dataset.extender;
        $('extNumero').textContent = btn.dataset.numero;
        costo = parseFloat(btn.dataset.costo) || 0;
        bateria = btn.dataset.bateria === '' ? null : Number(btn.dataset.bateria);
        $('extMinutos').value = 15;
        $('extPago').value = '';
        recalcular();
        bootstrap.Modal.getOrCreateInstance(modalExt).show();
    }));

    $('extRapidos').addEventListener('click', (e) => {
        const b = e.target.closest('.quick');
        if (!b) return;
        $('extMinutos').value = b.dataset.min;
        recalcular();
    });
    $('extMinutos').addEventListener('input', recalcular);
    $('extPago').addEventListener('input', recalcular);
    modalExt.addEventListener('shown.bs.modal', () => $('extPago').focus());
}
