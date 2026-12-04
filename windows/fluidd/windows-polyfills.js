/* Klipper for Windows: small polyfills so that Fluidd also runs in older
 * browsers - the last Chrome / Edge / Opera for Windows 7 and 8.1
 * (Chromium 109) and Firefox ESR 115 lack some newer functions that
 * Fluidd uses (for example AbortSignal.any() when it connects to
 * Moonraker).  Every function is only added if the browser lacks it.
 *
 * This file may be distributed under the terms of the GNU GPLv3 license.
 */
(function () {
  "use strict";
  function define(obj, name, fn) {
    if (obj && typeof obj[name] === "undefined") {
      Object.defineProperty(obj, name, {
        value: fn, writable: true, configurable: true, enumerable: false
      });
    }
  }

  // AbortSignal.any (Chrome 116, Firefox 124), AbortSignal.timeout
  if (typeof AbortSignal !== "undefined") {
    define(AbortSignal, "any", function (signals) {
      var controller = new AbortController();
      var list = Array.prototype.slice.call(signals);
      for (var i = 0; i < list.length; i++) {
        if (list[i].aborted) {
          controller.abort(list[i].reason);
          return controller.signal;
        }
      }
      function onAbort() {
        for (var j = 0; j < list.length; j++) {
          list[j].removeEventListener("abort", onAbort);
        }
        controller.abort(this.reason);
      }
      for (var k = 0; k < list.length; k++) {
        list[k].addEventListener("abort", onAbort);
      }
      return controller.signal;
    });
    define(AbortSignal, "timeout", function (ms) {
      var controller = new AbortController();
      setTimeout(function () {
        controller.abort(new DOMException("signal timed out", "TimeoutError"));
      }, ms);
      return controller.signal;
    });
  }

  // URL.canParse (Chrome 120), URL.parse (Chrome 126)
  if (typeof URL !== "undefined") {
    define(URL, "canParse", function (url, base) {
      try { new URL(url, base); return true; } catch (e) { return false; }
    });
    define(URL, "parse", function (url, base) {
      try { return new URL(url, base); } catch (e) { return null; }
    });
  }

  // Array (Chrome 110): toSorted, toReversed, toSpliced, with
  define(Array.prototype, "toSorted", function (compare) {
    return Array.prototype.slice.call(this).sort(compare);
  });
  define(Array.prototype, "toReversed", function () {
    return Array.prototype.slice.call(this).reverse();
  });
  define(Array.prototype, "toSpliced", function () {
    var copy = Array.prototype.slice.call(this);
    Array.prototype.splice.apply(copy, arguments);
    return copy;
  });
  define(Array.prototype, "with", function (index, value) {
    var copy = Array.prototype.slice.call(this);
    var i = Math.trunc(index) || 0;
    if (i < 0) i += copy.length;
    if (i < 0 || i >= copy.length) throw new RangeError("Invalid index");
    copy[i] = value;
    return copy;
  });

  // Promise.withResolvers (Chrome 119)
  define(Promise, "withResolvers", function () {
    var result = {};
    result.promise = new Promise(function (resolve, reject) {
      result.resolve = resolve;
      result.reject = reject;
    });
    return result;
  });

  // Object.groupBy / Map.groupBy (Chrome 117)
  define(Object, "groupBy", function (items, callback) {
    var groups = Object.create(null), index = 0;
    Array.from(items).forEach(function (item) {
      var key = callback(item, index++);
      (groups[key] || (groups[key] = [])).push(item);
    });
    return groups;
  });
  define(Map, "groupBy", function (items, callback) {
    var groups = new Map(), index = 0;
    Array.from(items).forEach(function (item) {
      var key = callback(item, index++);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(item);
    });
    return groups;
  });

  // Set methods (Chrome 122)
  function keysOf(other) {
    return Array.from(typeof other.keys === "function" ? other.keys() : other);
  }
  define(Set.prototype, "union", function (other) {
    var result = new Set(this);
    keysOf(other).forEach(function (v) { result.add(v); });
    return result;
  });
  define(Set.prototype, "intersection", function (other) {
    var result = new Set();
    this.forEach(function (v) { if (other.has(v)) result.add(v); });
    return result;
  });
  define(Set.prototype, "difference", function (other) {
    var result = new Set();
    this.forEach(function (v) { if (!other.has(v)) result.add(v); });
    return result;
  });
  define(Set.prototype, "symmetricDifference", function (other) {
    var self = this, result = new Set(this);
    keysOf(other).forEach(function (v) {
      if (self.has(v)) result.delete(v); else result.add(v);
    });
    return result;
  });
  define(Set.prototype, "isSubsetOf", function (other) {
    var ok = true;
    this.forEach(function (v) { if (!other.has(v)) ok = false; });
    return ok;
  });
  define(Set.prototype, "isSupersetOf", function (other) {
    var self = this;
    return keysOf(other).every(function (v) { return self.has(v); });
  });
  define(Set.prototype, "isDisjointFrom", function (other) {
    var ok = true;
    this.forEach(function (v) { if (other.has(v)) ok = false; });
    return ok;
  });

  // String (Chrome 111)
  define(String.prototype, "isWellFormed", function () {
    return !/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(^|[^\uD800-\uDBFF])[\uDC00-\uDFFF]/.test(String(this));
  });
  define(String.prototype, "toWellFormed", function () {
    return String(this).replace(
      /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|([^\uD800-\uDBFF]|^)[\uDC00-\uDFFF]/g,
      function (m, prev) { return prev === undefined ? "�" : prev + "�"; });
  });

  // Symbol.dispose / asyncDispose (used as object keys)
  if (typeof Symbol === "function") {
    if (!Symbol.dispose) Symbol.dispose = Symbol.for("Symbol.dispose");
    if (!Symbol.asyncDispose) Symbol.asyncDispose = Symbol.for("Symbol.asyncDispose");
  }
})();
