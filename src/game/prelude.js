// The global functions of the script on top of the Python host (see host.py).
// quickjs callbacks only return plain values, so structured results travel as JSON.
var console = {};
(function () {
  function text(v) {
    if (typeof v === 'object' && v !== null) { try { return JSON.stringify(v); } catch (e) {} }
    return String(v);
  }
  function write() { __log(Array.prototype.map.call(arguments, text).join(' ')); }
  console.log = console.info = console.warn = console.error = console.debug = write;
})();

function getScreenSize() { return JSON.parse(__screenSize()); }
function getImageSize(img) { return JSON.parse(__imageSize(img)); }
function getImageColor(img, x, y) {
  var c = __imageColor(img, x, y);
  return {r: (c >> 16) & 255, g: (c >> 8) & 255, b: c & 255, a: 0};
}
function houghCircles(img, method, dp, minDist, p1, p2, minR, maxR) {
  return JSON.parse(__houghCircles(img, method, dp, minDist, p1, p2, minR, maxR));
}
function httpClient(method, url, body, headers) {
  return __httpClient(method, url, body || '', JSON.stringify(headers || {}));
}
// The original's paid notification service: not available here.
function getUserPlan() { return -1; }
function sendNormalMessage() { return ''; }
