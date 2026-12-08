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

  function shouldSkipTilt(el) {
    return !!el.closest('[data-no-tilt]');
  }

  if (!reduceMotion) {
    document.querySelectorAll(cardSelector).forEach(function (el) {
      if (!shouldSkipTilt(el)) attachSpotlight(el);
    });
    document.querySelectorAll(tiltSelector).forEach(function (el) {
      if (!shouldSkipTilt(el)) attachTilt(el);
    });
  }

  /* Custom upload zone: filename + image preview + drag and drop. */
  var zone = document.querySelector('.upload-zone');
  var input = zone ? zone.querySelector('input[type="file"]') : null;
  var fileName = document.getElementById('fileName');
  var preview = document.getElementById('uploadPreview');
  var previewFallback = document.getElementById('uploadPreviewFallback');
  var uploadIcon = document.getElementById('uploadIcon');
  var uploadTitle = document.getElementById('uploadTitle');
  var uploadSubtitle = document.getElementById('uploadSubtitle');

  function clearPreview() {
    if (preview) {
      preview.removeAttribute('src');
      preview.hidden = true;
    }
    if (previewFallback) previewFallback.hidden = true;
    if (zone) zone.classList.remove('has-preview');
    if (uploadIcon) uploadIcon.style.display = '';
    if (uploadTitle) uploadTitle.textContent = 'Drop a board image here';
    if (uploadSubtitle) uploadSubtitle.textContent = 'or click to browse — PNG or JPG, top-down works best';
    if (fileName) fileName.textContent = '';
  }

  function showPreview(file) {
    if (!file) {
      clearPreview();
      return;
    }
    if (fileName) fileName.textContent = file.name;
    if (uploadTitle) uploadTitle.textContent = 'Image selected';
    if (uploadSubtitle) uploadSubtitle.textContent = 'Click or drop another image to replace it.';
    if (previewFallback) previewFallback.hidden = true;

    if (!file.type || file.type.indexOf('image/') !== 0) {
      if (preview) { preview.hidden = true; preview.removeAttribute('src'); }
      if (zone) zone.classList.remove('has-preview');
      if (uploadIcon) uploadIcon.style.display = '';
      return;
    }

    var reader = new FileReader();
    reader.onload = function (e) {
      if (!preview) return;
      preview.src = e.target.result;
      preview.hidden = false;
      if (previewFallback) previewFallback.hidden = true;
      if (zone) zone.classList.add('has-preview');
      if (uploadIcon) uploadIcon.style.display = 'none';
    };
    reader.readAsDataURL(file);
  }

  function handleFiles() {
    if (!input) return;
    var file = input.files && input.files[0];
    if (file) showPreview(file);
    else clearPreview();
  }

  if (zone && input) {
    input.addEventListener('change', handleFiles);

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
        handleFiles();
      }
    });
  }
})();

  /* Profile dropdown */
  var avatarBtn = document.getElementById('avatarBtn');
  var profileDropdown = document.getElementById('profileDropdown');
  var profileMenu = document.getElementById('profileMenu');

  function closeProfileMenu() {
    if (!profileDropdown || !avatarBtn) return;
    profileDropdown.classList.remove('open');
    avatarBtn.setAttribute('aria-expanded', 'false');
  }

  function openProfileMenu() {
    if (!profileDropdown || !avatarBtn) return;
    profileDropdown.classList.add('open');
    avatarBtn.setAttribute('aria-expanded', 'true');
  }

  if (avatarBtn && profileDropdown && profileMenu) {
    avatarBtn.addEventListener('click', function (event) {
      event.preventDefault();
      event.stopPropagation();
      if (profileDropdown.classList.contains('open')) closeProfileMenu();
      else openProfileMenu();
    });

    document.addEventListener('click', function (event) {
      if (!profileMenu.contains(event.target)) closeProfileMenu();
    });

    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape') closeProfileMenu();
    });
  }

  /* Board themes — shared by Play and Live Spectator. */
  (function () {
    var STORAGE_KEY = 'chesslens:board-theme';
    var THEMES = ['classic', 'wood', 'glass'];
    var selects = document.querySelectorAll('[data-board-theme]');
    if (!selects.length) return;

    function normalizeTheme(theme) {
      return THEMES.indexOf(theme) === -1 ? 'classic' : theme;
    }

    function applyTheme(theme, persist) {
      theme = normalizeTheme(theme);

      Array.prototype.forEach.call(selects, function (select) {
        var targetId = select.getAttribute('data-board-theme-target');
        var board = targetId ? document.getElementById(targetId) : null;

        if (board) {
          THEMES.forEach(function (name) {
            board.classList.toggle('board-theme-' + name, name === theme);
          });
        }
        if (select.value !== theme) select.value = theme;
      });

      if (persist) {
        try {
          localStorage.setItem(STORAGE_KEY, theme);
        } catch (err) {
          /* Storage can be disabled; the current page still updates. */
        }
      }
    }

    var saved = 'classic';
    try {
      saved = normalizeTheme(localStorage.getItem(STORAGE_KEY));
    } catch (err) {
      saved = 'classic';
    }
    applyTheme(saved, false);

    Array.prototype.forEach.call(selects, function (select) {
      select.addEventListener('change', function () {
        applyTheme(select.value, true);
      });
    });

    window.addEventListener('storage', function (event) {
      if (event.key === STORAGE_KEY) applyTheme(event.newValue || 'classic', false);
    });
  })();
