/* ChessLens interaction layer: cursor spotlight + machined card tilt. */
(function () {
  'use strict';

  var TILT_MAX = 4; // degrees
  var reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var cardSelector = '.card, .panel, .upload-zone, .recent-item, .stat-card, .login-card';
  var tiltSelector = '.card, .upload-zone, .recent-item, .stat-card, .login-card';

  function setSpotlight(el, x, y) {
    el.style.setProperty('--mouse-x', x + 'px');
    el.style.setProperty('--mouse-y', y + 'px');
  }

  function clearSpotlight(el) {
    el.style.removeProperty('--mouse-x');
    el.style.removeProperty('--mouse-y');
  }

  /* Spotlight: track cursor position over card elements. */
  function attachSpotlight(el) {
    var rect = null;
    var raf = null;
    var px = 0;
    var py = 0;

    function paint() {
      raf = null;
      if (!rect) return;
      setSpotlight(el, px - rect.left, py - rect.top);
    }

    el.addEventListener('pointerenter', function (event) {
      rect = el.getBoundingClientRect();
      px = event.clientX;
      py = event.clientY;
      if (raf === null) raf = requestAnimationFrame(paint);
    });

    el.addEventListener('pointermove', function (event) {
      if (!rect) rect = el.getBoundingClientRect();
      px = event.clientX;
      py = event.clientY;
      if (raf === null) raf = requestAnimationFrame(paint);
    });

    el.addEventListener('pointerleave', function () {
      if (raf !== null) {
        cancelAnimationFrame(raf);
        raf = null;
      }
      rect = null;
      clearSpotlight(el);
    });
  }

  /* Tilt + spotlight: leaf cards. */
  function attachTilt(el) {
    var rect = null;
    var raf = null;
    var px = 0;
    var py = 0;

    function paint() {
      raf = null;
      if (!rect) return;

      var nx = (px - rect.left) / rect.width;
      var ny = (py - rect.top) / rect.height;
      var rotateX = (0.5 - ny) * TILT_MAX * 2;
      var rotateY = (nx - 0.5) * TILT_MAX * 2;

      el.style.transform =
        'perspective(900px) rotateX(' + rotateX.toFixed(2) + 'deg) rotateY(' + rotateY.toFixed(2) + 'deg)';
      setSpotlight(el, px - rect.left, py - rect.top);
    }

    el.addEventListener('pointerenter', function (event) {
      rect = el.getBoundingClientRect();
      px = event.clientX;
      py = event.clientY;
    });

    el.addEventListener('pointermove', function (event) {
      if (!rect) rect = el.getBoundingClientRect();
      px = event.clientX;
      py = event.clientY;
      if (raf === null) raf = requestAnimationFrame(paint);
    });

    el.addEventListener('pointerleave', function () {
      if (raf !== null) {
        cancelAnimationFrame(raf);
        raf = null;
      }
      rect = null;
      el.style.transform = '';
      clearSpotlight(el);
    });
  }

  if (!reduceMotion) {
    document.querySelectorAll(cardSelector).forEach(attachSpotlight);
    document.querySelectorAll(tiltSelector).forEach(attachTilt);
  }

  /* Custom upload zone: filename readout + drag and drop into the hidden input. */
  var zone = document.querySelector('.upload-zone');
  var input = zone ? zone.querySelector('input[type="file"]') : null;
  var fileName = document.getElementById('fileName');

  function showFileName() {
    if (!fileName || !input) return;
    fileName.textContent = input.files && input.files[0] ? input.files[0].name : '';
  }

  if (zone && input) {
    input.addEventListener('change', showFileName);

    ['dragenter', 'dragover'].forEach(function (type) {
      zone.addEventListener(type, function (event) {
        event.preventDefault();
        event.stopPropagation();
        zone.classList.add('dragover');
      });
    });

    ['dragleave', 'dragend', 'drop'].forEach(function (type) {
      zone.addEventListener(type, function (event) {
        event.preventDefault();
        event.stopPropagation();
        if (type !== 'drop') zone.classList.remove('dragover');
      });
    });

    zone.addEventListener('drop', function (event) {
      zone.classList.remove('dragover');
      var files = event.dataTransfer && event.dataTransfer.files;
      if (!files || !files.length) return;

      try {
        var transfer = new DataTransfer();
        Array.prototype.forEach.call(files, function (file) {
          transfer.items.add(file);
        });
        input.files = transfer.files;
        input.dispatchEvent(new Event('change', { bubbles: true }));
      } catch (err) {
        showFileName();
      }
    });
  }
})();
