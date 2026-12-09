// pdf-drafter render hook: injected into every rendered document before its own scripts.
// Requests (fetch, XHR, images, fonts, beacons, EventSource …) are intercepted by the renderer
// itself; WebSocket connections are not, so they are recorded here. They cannot connect anyway:
// the browser runs with an unreachable proxy.
(function () {
  if (window.__drafterBlocked) return;
  var log = window.__drafterBlocked = [];
  function ext(u) {
    try { var x = new URL(String(u), location.href); return /^(https?|wss?):$/.test(x.protocol) ? x.href : null; }
    catch (e) { return null; }
  }
  if (window.WebSocket) {
    var WS = window.WebSocket;
    window.WebSocket = function (u, p) {
      var e = ext(u);
      if (e && log.length < 200) log.push("websocket " + e);
      return p === undefined ? new WS(u) : new WS(u, p);
    };
    window.WebSocket.prototype = WS.prototype;
  }
})();
