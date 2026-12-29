(function () {
  'use strict';

  var MESES = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre'];
  var DIAS = ['domingo', 'lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado'];

  function $(id) { return document.getElementById(id); }

  function dinero(valor) {
    var n = Math.round(Number(valor) || 0);
    return '$ ' + n.toLocaleString('es-CO');
  }

  function pad(n) { return String(n).padStart(2, '0'); }

  function diasDelMes(anio, mes) {
    return new Date(anio, mes, 0).getDate();
  }

  function fechaCuota(anio, mes, dia) {
    var ultimo = diasDelMes(anio, mes);
    return new Date(anio, mes - 1, Math.min(dia, ultimo));
  }

  function mesesSeleccionados() {
    return Array.prototype.map.call(
      document.querySelectorAll('#acuerdo-meses input[name="meses_pago"]:checked'),
      function (el) { return el.value; }
    ).sort();
  }

  function pintarMeses(anio, mesInicio, cuotas) {
    var box = $('acuerdo-meses');
    if (!box) return;
    var html = '';
    for (var i = 1; i <= 12; i++) {
      var clave = anio + '-' + pad(i);
      var checked = false;
      if (mesInicio) {
        var start = Number(String(mesInicio).split('-')[1]);
        var yearStart = Number(String(mesInicio).split('-')[0]);
        if (yearStart === Number(anio) && i >= start && i < start + cuotas) checked = true;
      }
      html += '<label class="flex items-center gap-2 rounded-xl border px-3 py-2 text-sm cursor-pointer ' +
        (checked ? 'border-emerald-300 bg-emerald-50 text-emerald-900' : 'border-slate-200 bg-white text-slate-700') + '">' +
        '<input type="checkbox" name="meses_pago" value="' + clave + '" class="acuerdo-mes rounded border-slate-300 text-emerald-600"' +
        (checked ? ' checked' : '') + '> ' + MESES[i - 1] + '</label>';
    }
    box.innerHTML = html;
  }

  function actualizarEstiloMeses() {
    document.querySelectorAll('#acuerdo-meses label').forEach(function (label) {
      var input = label.querySelector('input');
      var on = input && input.checked;
      label.className = 'flex items-center gap-2 rounded-xl border px-3 py-2 text-sm cursor-pointer ' +
        (on ? 'border-emerald-300 bg-emerald-50 text-emerald-900' : 'border-slate-200 bg-white text-slate-700');
    });
  }

  function actualizarVista() {
    var valor = Number(($('acuerdo-valor') || {}).value || 0);
    var cuotas = Number(($('acuerdo-cuotas') || {}).value || 0);
    var dia = Number(($('acuerdo-dia') || {}).value || 0);
    var meses = mesesSeleccionados();
    var contador = $('acuerdo-meses-contador');
    if (contador) contador.textContent = meses.length + ' de ' + (cuotas || 0) + ' meses seleccionados';

    var cuerpo = $('acuerdo-preview-body');
    var totalEl = $('acuerdo-preview-total');
    var aviso = $('acuerdo-preview-aviso');
    if (!cuerpo) return;

    if (!valor || !dia || !meses.length) {
      cuerpo.innerHTML = '<tr><td colspan="3" class="px-3 py-4 text-sm text-slate-400">Complete valor, día y meses para ver las cuotas.</td></tr>';
      if (totalEl) totalEl.textContent = dinero(0);
      if (aviso) aviso.textContent = '';
      return;
    }

    var base = Math.round(valor / meses.length);
    var filas = meses.map(function (clave, idx) {
      var partes = clave.split('-');
      var fecha = fechaCuota(Number(partes[0]), Number(partes[1]), dia);
      var monto = idx < meses.length - 1 ? base : (valor - base * (meses.length - 1));
      var textoFecha = pad(fecha.getDate()) + '-' + pad(fecha.getMonth() + 1) + '-' + fecha.getFullYear() + '  ' + DIAS[fecha.getDay()];
      return '<tr class="border-t border-slate-100"><td class="px-3 py-2">' + (idx + 1) + '</td><td class="px-3 py-2">' + textoFecha + '</td><td class="px-3 py-2 text-right font-semibold">' + dinero(monto) + '</td></tr>';
    });
    cuerpo.innerHTML = filas.join('');
    if (totalEl) totalEl.textContent = dinero(valor);
    if (aviso) {
      aviso.textContent = meses.length === cuotas ? '' : 'Seleccione exactamente ' + cuotas + ' mes(es).';
    }
    var hiddenFecha = $('acuerdo-fecha-compromiso');
    if (hiddenFecha && meses[0]) {
      var p = meses[0].split('-');
      var f = fechaCuota(Number(p[0]), Number(p[1]), dia);
      hiddenFecha.value = f.getFullYear() + '-' + pad(f.getMonth() + 1) + '-' + pad(f.getDate());
    }
    var hiddenInicio = $('acuerdo-mes-inicio');
    if (hiddenInicio && meses[0]) hiddenInicio.value = meses[0];
  }

  function actualizarEtiquetasMes() {
    var anio = Number(($('acuerdo-anio') || {}).value || new Date().getFullYear());
    var select = $('acuerdo-mes');
    if (!select) return;
    Array.prototype.forEach.call(select.options, function (opt, idx) {
      opt.textContent = MESES[idx] + ' de ' + anio;
    });
  }

  function sincronizarDesdeControles() {
    var mes = Number(($('acuerdo-mes') || {}).value || 1);
    var anio = Number(($('acuerdo-anio') || {}).value || new Date().getFullYear());
    var cuotas = Math.max(1, Number(($('acuerdo-cuotas') || {}).value || 1));
    actualizarEtiquetasMes();
    pintarMeses(anio, anio + '-' + pad(mes), cuotas);
    actualizarVista();
  }

  window.abrirAcuerdoPago = function () {
    var modal = $('modal-acuerdo-pago');
    if (!modal) return;
    modal.classList.remove('hidden');
    sincronizarDesdeControles();
  };

  window.cerrarAcuerdoPago = function () {
    var modal = $('modal-acuerdo-pago');
    if (modal) modal.classList.add('hidden');
  };

  window.prepararAcuerdoPago = function (form) {
    var buscar = $('a-buscar');
    if (buscar) {
      var visible = String(buscar.value || '').trim();
      if (window.seleccionarContacto) window.seleccionarContacto(visible);
      var id = visible.split(' - ')[0].trim();
      if (!id) {
        window.alert('Seleccione una persona del directorio de Contactos.');
        return false;
      }
      buscar.value = id;
    }
    var meses = mesesSeleccionados();
    var cuotas = Number(($('acuerdo-cuotas') || {}).value || 0);
    if (meses.length !== cuotas) {
      window.alert('Seleccione exactamente ' + cuotas + ' mes(es) de pago.');
      return false;
    }
    actualizarVista();
    return true;
  };

  document.addEventListener('DOMContentLoaded', function () {
    var modal = $('modal-acuerdo-pago');
    if (!modal) return;
    ['acuerdo-valor', 'acuerdo-cuotas', 'acuerdo-dia', 'acuerdo-mes', 'acuerdo-anio'].forEach(function (id) {
      var el = $(id);
      if (!el) return;
      el.addEventListener('input', function () {
        if (id === 'acuerdo-cuotas' || id === 'acuerdo-mes' || id === 'acuerdo-anio') sincronizarDesdeControles();
        else actualizarVista();
      });
      el.addEventListener('change', function () {
        if (id === 'acuerdo-cuotas' || id === 'acuerdo-mes' || id === 'acuerdo-anio') sincronizarDesdeControles();
        else actualizarVista();
      });
    });
    modal.addEventListener('change', function (ev) {
      if (ev.target && ev.target.classList.contains('acuerdo-mes')) {
        actualizarEstiloMeses();
        actualizarVista();
      }
    });
  });
})();
