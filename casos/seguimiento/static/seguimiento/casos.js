// Dibuja cada recorrido sobre el diagrama de su ficha con bpmn-js 18.31.1 (la misma versión que la página Por dentro
// y Barda), con los estados del recorrido: hecho, en espera, salió mal, desvío y dónde va. Si la biblioteca no carga,
// la lista de pasos de al lado dice lo mismo.
(function(){
  const datos = document.getElementById('dibujos');
  if(!datos) return;
  const dibujos = JSON.parse(datos.textContent);
  const URL = 'https://unpkg.com/bpmn-js@18.31.1/dist/bpmn-navigated-viewer.production.min.js';
  const FONT = '"Atkinson Hyperlegible Next",system-ui,sans-serif';
  function cargar(){
    return window.BpmnJS ? Promise.resolve(window.BpmnJS) : new Promise((ok, no) => {
      const s = document.createElement('script'); s.src = URL; s.onload = () => ok(window.BpmnJS); s.onerror = no; document.head.append(s);
    });
  }
  // Las decisiones grandes llevan la pregunta dentro del rombo, como en la página Por dentro y en Barda (PR #32).
  const grande = e => e.type === 'bpmn:ExclusiveGateway' && e.width >= 120;
  function Preguntas(eventBus, bpmnRenderer, textRenderer){
    eventBus.on('render.shape', 1500, (event, {gfx, element}) => {
      if(element.type === 'label' && grande(element.labelTarget)){ element.hidden = true; return gfx; }
      if(!grande(element)) return undefined;
      const rombo = bpmnRenderer.drawShape(gfx, element);
      gfx.querySelectorAll('path').forEach(p => p.remove());
      const {width, height} = element;
      const texto = textRenderer.createText(element.businessObject.name || '', {box: {width, height}, align: 'center-middle',
        padding: {left: width / 5, right: width / 5, top: height / 5, bottom: height / 5}, style: {fontSize: 15}});
      texto.classList.add('djs-label'); gfx.append(texto); return rombo;
    });
  }
  Preguntas.$inject = ['eventBus', 'bpmnRenderer', 'textRenderer'];
  const preguntas = {__init__: ['preguntas'], preguntas: ['type', Preguntas]};
  async function dibujar(caja, d){
    let Ctor;
    try { Ctor = await cargar(); } catch(e){ caja.textContent = 'No se pudo cargar el diagrama. Los pasos están en la lista.'; return; }
    const visor = new Ctor({container: caja, textRenderer: {defaultStyle: {fontFamily: FONT, fontSize: 16, lineHeight: 1.25}, externalStyle: {fontFamily: FONT, fontSize: 14}}, additionalModules: [preguntas]});
    try { await visor.importXML(d.xml); } catch(e){ caja.textContent = 'Este diagrama no se pudo dibujar.'; return; }
    const canvas = visor.get('canvas'), registro = visor.get('elementRegistry');
    registro.forEach(el => {
      if(el.type === 'label' || el.type === 'bpmn:Process') return;
      const estado = d.estados[el.id];
      if(el.type === 'bpmn:SequenceFlow'){ if(d.tomadas.includes(el.id)) canvas.addMarker(el.id, 'run-taken'); return; }
      if(estado) canvas.addMarker(el.id, 'run-' + estado); else canvas.addMarker(el.id, 'run-faded');
    });
    // Todo el ancho del diagrama a la vista (sin pasar de tamaño real), y bajar hasta donde va el caso.
    const marcados = registro.filter(el => d.estados[el.id] && el.type !== 'bpmn:SequenceFlow');
    const actual = marcados.find(el => d.estados[el.id] === 'current') || marcados.find(el => d.estados[el.id] === 'waiting') || marcados[marcados.length - 1];
    function encuadrar(){
      canvas.zoom('fit-viewport');
      const todo = canvas.viewbox().inner, m = 24;
      const z = Math.min(1, Math.max(0.62, caja.clientWidth / (todo.width + 2 * m)));
      const w = caja.clientWidth / z, h = caja.clientHeight / z;
      const entre = (v, min, max) => max < min ? (min + max) / 2 : Math.max(min, Math.min(v, max));
      let x = todo.x + todo.width / 2 - w / 2, y = todo.y - m;
      if(todo.width + 2 * m > w) x = entre(actual ? actual.x + actual.width / 2 - w / 2 : todo.x - m, todo.x - m, todo.x + todo.width + m - w);
      if(actual && todo.height + 2 * m > h){
        y = entre(actual.y + actual.height / 2 - h / 2.5, todo.y - m, todo.y + todo.height + m - h);
        // Que ninguna caja quede cortada en el borde de arriba.
        registro.forEach(el => { if(el.waypoints || el.type === 'label' || el.type === 'bpmn:Process') return;
          if(el.y < y && el.y + el.height > y) y = el.y - m; });
      }
      canvas.viewbox({x, y, width: w, height: h});
    }
    encuadrar();
    caja.closest('.panel')?.querySelector('[data-todo]')?.addEventListener('click', () => canvas.zoom('fit-viewport', 'auto'));
  }
  document.querySelectorAll('[data-dibujo]').forEach(caja => dibujar(caja, dibujos[Number(caja.dataset.dibujo)]));
})();
