// Utilidades compartidas por todas las pantallas

const PR = {
    csrf: document.querySelector('meta[name="csrf-token"]')?.content || '',

    dinero(valor) {
        return '$' + Number(valor || 0).toLocaleString('es-MX', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    },

    // Formatea segundos como "1 h 05 min", "12:34" o "0:45"
    duracion(segundos) {
        segundos = Math.max(0, Math.floor(segundos));
        const h = Math.floor(segundos / 3600);
        const m = Math.floor((segundos % 3600) / 60);
        const s = segundos % 60;
        if (h > 0) return `${h} h ${String(m).padStart(2, '0')} min`;
        return `${m}:${String(s).padStart(2, '0')}`;
    },

    async postJSON(url, datos) {
        const res = await fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': PR.csrf },
            body: JSON.stringify(datos),
        });
        try {
            return await res.json();
        } catch {
            return { success: false, error: 'El servidor no respondió correctamente.' };
        }
    },

    aviso(mensaje, tipo = 'info') {
        const iconos = { success: 'check-circle-fill', danger: 'x-octagon-fill', warning: 'exclamation-triangle-fill', info: 'info-circle-fill' };
        const div = document.createElement('div');
        div.className = `flash flash-${tipo}`;
        div.setAttribute('role', 'alert');
        div.dataset.autohide = String(tipo === 'success' || tipo === 'info');
        div.innerHTML = `<i class="bi bi-${iconos[tipo] || iconos.info}"></i><div></div><button type="button" class="btn-close" aria-label="Cerrar"></button>`;
        div.querySelector('div').textContent = mensaje;
        document.getElementById('avisos').appendChild(div);
        PR.prepararAviso(div);
    },

    prepararAviso(el) {
        el.querySelector('.btn-close')?.addEventListener('click', () => el.remove());
        if (el.dataset.autohide === 'true') setTimeout(() => el.remove(), 5000);
    },
};

document.querySelectorAll('#avisos .flash').forEach(PR.prepararAviso);

// Reloj de la barra superior
const reloj = document.getElementById('reloj');
if (reloj) {
    const tic = () => { reloj.textContent = new Date().toLocaleTimeString('es-MX', { hour: '2-digit', minute: '2-digit' }); };
    tic();
    setInterval(tic, 15000);
}

// Formularios con data-confirm="¿Seguro?" piden confirmación antes de enviarse
document.addEventListener('submit', (e) => {
    const msg = e.target.dataset.confirm;
    if (msg && !confirm(msg)) e.preventDefault();
});
