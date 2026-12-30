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

  function diasDelMes(anio, mes) { return new Date(anio, mes, 0).getDate(); }

  function fechaCuota(anio, mes, dia) {
    return new Date(anio, mes - 1, Math.min(dia, diasDelMes(anio, mes)));
  }

  function pascua(anio) {
    var a = anio % 19, b = Math.floor(anio / 100), c = anio % 100;
    var d = Math.floor(b / 4), e = b % 4, f = Math.floor((b + 8) / 25);
    var g = Math.floor((b - f + 1) / 3), h = (19 * a + b - d - g + 15) % 30;
    var i = Math.floor(c / 4), k = c % 4, l = (32 + 2 * e + 2 * i - h - k) % 7;
    var m = Math.floor((a + 11 * h + 22 * l) / 451);
    var mes = Math.floor((h + l - 7 * m + 114) / 31);
    var dia = ((h + l - 7 * m + 114) % 31) + 1;
    return new Date(anio, mes - 1, dia);
  }

  function lunesSiguiente(fecha) {
    var d = new Date(fecha.getTime());
    var dia = d.getDay();
    if (dia !== 1) d.setDate(d.getDate() + ((8 - dia) % 7));
    return d;
  }

  function claveFecha(fecha) {
    return fecha.getFullYear() + '-' + pad(fecha.getMonth() + 1) + '-' + pad(fecha.getDate());
  }

  function festivos(anio) {
    var p = pascua(anio);
    var set = {};
    function add(fecha) { set[claveFecha(fecha)] = true; }
    [new Date(anio, 0, 1), new Date(anio, 4, 1), new Date(anio, 6, 20), new Date(anio, 7, 7), new Date(anio, 11, 8), new Date(anio, 11, 25)].forEach(add);
    add(new Date(p.getFullYear(), p.getMonth(), p.getDate() - 3));
    add(new Date(p.getFullYear(), p.getMonth(), p.getDate() - 2));
    [
      new Date(anio, 0, 6), new Date(anio, 2, 19), new Date(anio, 5, 29), new Date(anio, 7, 15),
      new Date(anio, 9, 12), new Date(anio, 10, 1), new Date(anio, 10, 11),
      new Date(p.getFullYear(), p.getMonth(), p.getDate() + 39),
      new Date(p.getFullYear(), p.getMonth(), p.getDate() + 60),
      new Date(p.getFullYear(), p.getMonth(), p.getDate() + 68)
    ].forEach(function (f) { add(lunesSiguiente(f)); });
    return set;
  }

  function diaNoHabil(fecha) {
    if (fecha.getDay() === 0 || fecha.getDay() === 6) return true;
    return !!festivos(fecha.getFullYear())[claveFecha(fecha)];
  }

  function sumarMeses(clave, n) {
    var p = clave.split('-');
    var anio = Number(p[0]);
    var mes = Number(p[1]) - 1 + n;
    anio += Math.floor(mes / 12);
    mes = (mes % 12) + 1;
    return anio + '-' + pad(mes);
  }

  function mesesSeleccionados() {
    return Array.prototype.map.call(
      document.querySelectorAll('#acuerdo-meses input[name="meses_pago"]:checked'),
      function (el) { return el.value; }
    ).sort();
  }

  function llenarMesInicial() {
    var select = $('acuerdo-mes-inicial');
    if (!select || select.options.length) return;
    var hidden = $('acuerdo-mes-inicio');
    var inicio = (hidden && hidden.value) || '';
    var hoy = new Date();
    var base = hoy.getFullYear() + '-' + pad(hoy.getMonth() + 1);
    if (!/^\d{4}-\d{2}$/.test(inicio)) inicio = sumarMeses(base, 1);
    for (var i = 0; i < 18; i++) {
      var clave = sumarMeses(base, i);
      var partes = clave.split('-');
      var opt = document.createElement('option');
      opt.value = clave;
      opt.textContent = MESES[Number(partes[1]) - 1] + ' de ' + partes[0];
      if (clave === inicio) opt.selected = true;
      select.appendChild(opt);
    }
  }

  function pintarMeses() {
    var box = $('acuerdo-meses');
    var inicio = ($('acuerdo-mes-inicial') || {}).value;
    var cuotas = Math.max(1, Number(($('acuerdo-cuotas') || {}).value || 1));
    if (!box || !inicio) return;
    var html = '';
    for (var i = 0; i < Math.max(cuotas, 12); i++) {
      var clave = sumarMeses(inicio, i);
      var partes = clave.split('-');
      var checked = i < cuotas;
      html += '<label class="flex items-center gap-2 rounded-xl border px-3 py-2 text-sm cursor-pointer ' +
        (checked ? 'border-emerald-300 bg-emerald-50 text-emerald-900' : 'border-slate-200 bg-white text-slate-700') + '">' +
        '<input type="checkbox" name="meses_pago" value="' + clave + '" class="acuerdo-mes rounded border-slate-300 text-emerald-600"' +
        (checked ? ' checked' : '') + '> ' + MESES[Number(partes[1]) - 1] + ' ' + partes[0] + '</label>';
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
    var hayNoHabil = false;
    var filas = meses.map(function (clave, idx) {
      var partes = clave.split('-');
      var fecha = fechaCuota(Number(partes[0]), Number(partes[1]), dia);
      var monto = idx < meses.length - 1 ? base : (valor - base * (meses.length - 1));
      var noHabil = diaNoHabil(fecha);
      if (noHabil) hayNoHabil = true;
      var textoFecha = pad(fecha.getDate()) + '-' + pad(fecha.getMonth() + 1) + '-' + fecha.getFullYear() + '  ' + DIAS[fecha.getDay()];
      var clase = noHabil ? ' text-rose-700 font-bold' : '';
      return '<tr class="border-t border-slate-100"><td class="px-3 py-2">' + (idx + 1) + '</td><td class="px-3 py-2' + clase + '">' + textoFecha + (noHabil ? ' · día no hábil' : '') + '</td><td class="px-3 py-2 text-right font-semibold whitespace-nowrap">' + dinero(monto) + '</td></tr>';
    });
    cuerpo.innerHTML = filas.join('');
    if (totalEl) totalEl.textContent = dinero(valor);
    if (aviso) {
      var textos = [];
      if (meses.length !== cuotas) textos.push('Seleccione exactamente ' + cuotas + ' mes(es).');
      if (hayNoHabil) textos.push('Las fechas en rojo caen en fin de semana o festivo. No se mueven solas.');
      aviso.textContent = textos.join(' ');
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

  function sincronizarDesdeControles() {
    llenarMesInicial();
    pintarMeses();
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
    llenarMesInicial();
    ['acuerdo-valor', 'acuerdo-cuotas', 'acuerdo-dia', 'acuerdo-mes-inicial'].forEach(function (id) {
      var el = $(id);
      if (!el) return;
      el.addEventListener('input', function () {
        if (id === 'acuerdo-cuotas' || id === 'acuerdo-mes-inicial') sincronizarDesdeControles();
        else actualizarVista();
      });
      el.addEventListener('change', function () {
        if (id === 'acuerdo-cuotas' || id === 'acuerdo-mes-inicial') sincronizarDesdeControles();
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
