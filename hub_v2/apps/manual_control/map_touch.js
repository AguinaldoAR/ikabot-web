// The game map handles mouse dragging but has no equivalent touch gesture (N-276).
// Keep this bridge inside the map: dialogs, controls and normal page scrolling
// retain the browser's behavior. A tap still follows the original island link.
(function () {
  if (window.__ikabotMapTouch) return;
  window.__ikabotMapTouch = true;

  var gesture = null;
  var suppressClickUntil = 0;
  var style = document.createElement('style');
  // Allow native two-finger zoom; only one-finger panning belongs to the game.
  style.textContent = '#worldmap { touch-action: pinch-zoom; }';
  document.head.appendChild(style);

  function mouse(type, point) {
    gesture.target.dispatchEvent(new MouseEvent(type, {
      bubbles: true, cancelable: true, view: window,
      clientX: point.clientX, clientY: point.clientY,
      screenX: point.screenX, screenY: point.screenY,
      button: 0, buttons: type === 'mouseup' ? 0 : 1
    }));
  }

  function finish() {
    if (gesture && gesture.dragging) {
      mouse('mouseup', gesture.last);
      suppressClickUntil = Date.now() + 700;
    }
    gesture = null;
  }

  document.addEventListener('touchstart', function (event) {
    // Adding another finger releases any mouse drag and leaves pinch zoom native.
    if (event.touches.length !== 1) { finish(); return; }
    suppressClickUntil = 0;
    var target = event.target instanceof Element ? event.target : null;
    if (!target || !target.closest('#worldmap') ||
        target.closest('button,input,select,textarea,[contenteditable]')) return;
    var point = event.touches[0];
    gesture = {target: target, id: point.identifier, start: point, last: point, dragging: false};
  }, {capture: true, passive: true});

  document.addEventListener('touchmove', function (event) {
    if (!gesture) return;
    if (event.touches.length !== 1) { finish(); return; }
    var point = event.touches[0];
    if (point.identifier !== gesture.id) { finish(); return; }
    // Prevent compatibility scrolling from taking over before the drag threshold.
    if (event.cancelable) event.preventDefault();
    gesture.last = point;
    if (!gesture.dragging) {
      var dx = point.clientX - gesture.start.clientX;
      var dy = point.clientY - gesture.start.clientY;
      if (dx * dx + dy * dy < 36) return;
      gesture.dragging = true;
      mouse('mousedown', gesture.start);
    }
    mouse('mousemove', point);
  }, {capture: true, passive: false});

  document.addEventListener('touchend', function (event) {
    if (!gesture) return;
    if (gesture.dragging && event.cancelable) event.preventDefault();
    finish();
  }, {capture: true, passive: false});
  document.addEventListener('touchcancel', finish, {capture: true, passive: true});
  window.addEventListener('blur', finish);

  document.addEventListener('click', function (event) {
    if (Date.now() < suppressClickUntil && event.target instanceof Element &&
        event.target.closest('#worldmap')) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, true);
})();
