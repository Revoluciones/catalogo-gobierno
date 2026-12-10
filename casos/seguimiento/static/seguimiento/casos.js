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
    // Centrar en donde va el caso, a un tamaño que se lea en el teléfono.
    const actual = registro.filter(el => d.estados[el.id] === 'current')[0] || registro.filter(el => d.estados[el.id])[0];
    canvas.zoom(caja.clientWidth < 600 ? 0.62 : 0.8);
    if(actual){
      const vb = canvas.viewbox();
      canvas.viewbox({x: actual.x + actual.width / 2 - vb.width / 2, y: actual.y + actual.height / 2 - vb.height / 2.6, width: vb.width, height: vb.height});
    }
    caja.closest('.panel')?.querySelector('[data-todo]')?.addEventListener('click', () => canvas.zoom('fit-viewport', 'auto'));
  }
  document.querySelectorAll('[data-dibujo]').forEach(caja => dibujar(caja, dibujos[Number(caja.dataset.dibujo)]));
})();
