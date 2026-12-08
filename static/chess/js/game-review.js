/* Game review: Chart.js evaluation graph + move classification dots. */
(function () {
  'use strict';

  var Y_LIMIT = 1000;
  var MATE_THRESHOLD = 9000;
  var MATE_SCORE = 10000;

  var dataEl = document.getElementById('eval-data');
  var panel = document.querySelector('[data-eval-panel]');
  var dotTooltipEl = null;
  if (!dataEl || !panel) return;

  var raw;
  try {
    raw = JSON.parse(dataEl.textContent || '[]');
  } catch (err) {
    raw = [];
  }
  if (!Array.isArray(raw)) raw = [];

  var entries = normalizeEntries(raw);
  if (!entries.length) {
    showChartMessage('No evaluation data available.');
    return;
  }

  annotateMoveHistory(entries);
  renderSummary(entries);
  renderGameSummary(entries);
  setupDotTooltip();

  if (typeof window.Chart === 'function') {
    renderChart(entries);
  } else {
    showChartMessage('Chart.js could not load. Check your connection and refresh.');
  }

  // -------------------------------------------------------------------------
  // Normalisation
  // -------------------------------------------------------------------------

  function normalizeEntries(items) {
    var result = [];
    items.forEach(function (item, index) {
      if (!item || typeof item !== 'object') return;
      var value = Number(item.eval);
      if (!isFinite(value)) return;

      var ply = Number(item.move);
      if (!isFinite(ply) || ply <= 0) ply = index + 1;

      var turn;
      if (item.turn === 'w' || item.turn === 'b') {
        turn = item.turn;
      } else {
        // After an odd-numbered ply Black is to move, so the stored
        // side-to-move score must be negated to get White's point of view.
        turn = ply % 2 === 0 ? 'w' : 'b';
      }

      result.push({
        ply: ply,
        raw: value,
        white: turn === 'w' ? value : -value,
        isMate: Math.abs(value) >= MATE_THRESHOLD,
        turn: turn,
        label: typeof item.label === 'string' ? item.label : '',
        tone: labelTone(item.label),
        san: '',
        moveLabel: ''
      });
    });
    return result;
  }

  function labelTone(label) {
    var value = String(label || '').trim().toLowerCase();
    if (value === 'best' || value === 'great' || value === 'brilliant' || value === 'excellent') {
      return 'best';
    }
    if (value === 'inaccuracy' || value === 'mistake') return 'inaccuracy';
    if (value === 'blunder' || value === 'miss') return 'blunder';
    return '';
  }

  // -------------------------------------------------------------------------
  // Move history annotations
  // -------------------------------------------------------------------------

  function annotateMoveHistory(list) {
    var table = document.querySelector('.move-history-table');
    if (!table) return;

    var cells = table.querySelectorAll('.move-san');
    var cursor = 0;

    Array.prototype.forEach.call(cells, function (cell) {
      if (cursor >= list.length) return;
      var san = String(cell.textContent || '').trim();
      if (!san || san === '—' || san === '–' || san === '-') return;

      var entry = list[cursor++];
      entry.san = san;

      var row = cell.closest ? cell.closest('.move-history-row') : null;
      var numberEl = row ? row.querySelector('.move-number') : null;
      if (numberEl) {
        entry.moveLabel = String(numberEl.textContent || '')
          .replace(/\s+/g, ' ')
          .trim()
          .replace(/\.$/, '');
      }

      if (!entry.tone) return;
      var cellWrap = cell.parentNode;
      if (!cellWrap || cellWrap.querySelector('.move-eval-dot')) return;

      var evalText = formatEvalPawns(entry);
      var tipText = evalText + (entry.label ? ' · ' + entry.label : '');
      var dot = document.createElement('span');
      dot.className = 'move-eval-dot is-' + entry.tone;
      dot.setAttribute('role', 'img');
      dot.setAttribute('tabindex', '0');
      dot.setAttribute('data-tip', tipText);
      dot.setAttribute(
        'aria-label',
        (entry.label || 'Move') + ', ' + evalText + (entry.san ? ', ' + entry.san : '')
      );
      dot.addEventListener('mouseenter', showDotTooltip);
      dot.addEventListener('mouseleave', hideDotTooltip);
      dot.addEventListener('focus', showDotTooltip);
      dot.addEventListener('blur', hideDotTooltip);
      cellWrap.insertBefore(dot, cell.nextSibling);
    });
  }

  function ensureDotTooltip() {
    if (dotTooltipEl) return dotTooltipEl;
    dotTooltipEl = document.createElement('div');
    dotTooltipEl.className = 'move-dot-tooltip';
    dotTooltipEl.setAttribute('role', 'tooltip');
    dotTooltipEl.hidden = true;
    document.body.appendChild(dotTooltipEl);
    return dotTooltipEl;
  }

  function setupDotTooltip() {
    ensureDotTooltip();
    window.addEventListener('scroll', hideDotTooltip, true);
    window.addEventListener('resize', hideDotTooltip);
  }

  function showDotTooltip(event) {
    var dot = event.currentTarget;
    if (!dot) return;
    var tip = ensureDotTooltip();
    tip.textContent = dot.getAttribute('data-tip') || '';
    tip.hidden = false;

    var rect = dot.getBoundingClientRect();
    var tipRect = tip.getBoundingClientRect();
    var below = rect.top - tipRect.height - 10 < 8;
    tip.classList.toggle('is-below', below);

    var left = rect.left + rect.width / 2;
    var minLeft = tipRect.width / 2 + 8;
    var maxLeft = window.innerWidth - tipRect.width / 2 - 8;
    tip.style.left = Math.max(minLeft, Math.min(maxLeft, left)) + 'px';
    tip.style.top = (below ? rect.bottom + 8 : rect.top - 8) + 'px';
  }

  function hideDotTooltip() {
    if (dotTooltipEl) dotTooltipEl.hidden = true;
  }

  // -------------------------------------------------------------------------
  // Summary
  // -------------------------------------------------------------------------

  function renderSummary(list) {
    var last = list[list.length - 1];
    var blunders = 0;
    var inaccuracies = 0;

    list.forEach(function (entry) {
      if (entry.tone === 'blunder') blunders += 1;
      if (entry.tone === 'inaccuracy') inaccuracies += 1;
    });

    setText(panel, '[data-eval-move-count]', String(list.length));
    setText(panel, '[data-eval-inaccuracies]', String(inaccuracies));
    setText(panel, '[data-eval-blunders]', String(blunders));
    setText(panel, '[data-eval-final]', formatEvalPawns(last));

    var finalEl = panel.querySelector('[data-eval-final]');
    if (finalEl) {
      finalEl.classList.toggle('is-white', last.white > 0);
      finalEl.classList.toggle('is-black', last.white < 0);
    }
  }

  function renderGameSummary(list) {
    var card = document.querySelector('[data-game-summary]');
    if (!card) return;

    var scoresBySide = { w: [], b: [] };
    var blunders = 0;
    var classified = 0;

    list.forEach(function (entry) {
      if (entry.tone === 'blunder') blunders += 1;
      if (!entry.tone) return;
      classified += 1;

      // `turn` is the side to move after the ply: White moves end on "b".
      var mover = entry.turn === 'b' ? 'w' : (entry.turn === 'w' ? 'b' : '');
      if (!mover) return;

      var score = entry.tone === 'blunder' ? 35 : (entry.tone === 'inaccuracy' ? 72 : 100);
      scoresBySide[mover].push(score);
    });

    function accuracy(side) {
      var values = scoresBySide[side];
      if (!values.length) return '—';
      var total = values.reduce(function (sum, value) { return sum + value; }, 0);
      return Math.round(total / values.length) + '%';
    }

    setText(card, '[data-game-summary-white]', classified ? accuracy('w') : '—');
    setText(card, '[data-game-summary-black]', classified ? accuracy('b') : '—');
    setText(card, '[data-game-summary-blunders]', String(blunders));
  }

  // -------------------------------------------------------------------------
  // Chart.js graph
  // -------------------------------------------------------------------------

  function renderChart(list) {
    var host = panel.querySelector('[data-eval-chart]');
    if (!host) return;

    host.innerHTML = '';
    var canvas = document.createElement('canvas');
    canvas.setAttribute('role', 'img');
    canvas.setAttribute(
      'aria-label',
      'Evaluation graph after ' + list.length + ' moves. Final evaluation ' +
        formatEvalPawns(list[list.length - 1]) + '.'
    );
    host.appendChild(canvas);

    var context = canvas.getContext('2d');
    if (!context) {
      showChartMessage('Canvas is not supported in this browser.');
      return;
    }

    var labels = list.map(moveNumber);
    var values = list.map(function (entry) {
      return Math.max(-Y_LIMIT, Math.min(Y_LIMIT, entry.white));
    });
    var pointColors = list.map(function (entry) {
      if (entry.tone === 'blunder') return '#ea7360';
      if (entry.tone === 'inaccuracy') return '#d7b46a';
      return entry.white >= 0 ? '#9fd3a6' : '#ea7360';
    });
    var pointRadii = list.map(function (entry) {
      return entry.tone === 'inaccuracy' || entry.tone === 'blunder' ? 3.5 : 0;
    });

    var reduceMotion = window.matchMedia &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    new window.Chart(context, {
      type: 'line',
      data: {
        labels: labels,
        datasets: [{
          data: values,
          fill: 'origin',
          backgroundColor: function (ctx) {
            return splitGradient(ctx.chart, 'fill');
          },
          borderColor: function (ctx) {
            return splitGradient(ctx.chart, 'line');
          },
          borderWidth: 2.4,
          tension: 0.22,
          cubicInterpolationMode: 'monotone',
          pointRadius: pointRadii,
          pointHoverRadius: 6,
          pointHitRadius: 14,
          pointBackgroundColor: pointColors,
          pointBorderColor: '#0b0b0d',
          pointBorderWidth: 1.5
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        clip: 10,
        animation: reduceMotion ? false : {
          duration: 650,
          easing: 'easeOutQuart'
        },
        interaction: {
          mode: 'index',
          intersect: false
        },
        layout: {
          padding: { top: 8, right: 10, left: 0, bottom: 0 }
        },
        scales: {
          x: {
            grid: {
              color: 'rgba(255, 255, 255, 0.045)',
              drawTicks: false
            },
            border: {
              color: 'rgba(255, 255, 255, 0.08)'
            },
            ticks: {
              color: '#8b9a93',
              padding: 8,
              maxRotation: 0,
              autoSkip: true,
              maxTicksLimit: 9,
              font: {
                family: 'Inter, system-ui, sans-serif',
                size: 10
              },
              callback: function (value) {
                var index = Number(value);
                // White and Black plies share a move number; show it once.
                if (index > 0 && labels[index] === labels[index - 1]) return '';
                return labels[index];
              }
            },
            title: {
              display: true,
              text: 'Move',
              color: '#8b9a93',
              font: {
                family: 'Inter, system-ui, sans-serif',
                size: 10,
                weight: '600'
              },
              padding: { top: 6 }
            }
          },
          y: {
            min: -Y_LIMIT,
            max: Y_LIMIT,
            grid: {
              color: function (ctx) {
                return ctx.tick && ctx.tick.value === 0
                  ? 'rgba(243, 240, 232, 0.3)'
                  : 'rgba(255, 255, 255, 0.055)';
              },
              lineWidth: function (ctx) {
                return ctx.tick && ctx.tick.value === 0 ? 1.2 : 1;
              },
              drawTicks: false
            },
            border: { display: false },
            ticks: {
              stepSize: 500,
              color: '#8b9a93',
              padding: 8,
              font: {
                family: 'Inter, system-ui, sans-serif',
                size: 10
              },
              callback: function (value) {
                return value > 0 ? '+' + value : String(value);
              }
            },
            title: {
              display: true,
              text: 'Centipawns',
              color: '#8b9a93',
              font: {
                family: 'Inter, system-ui, sans-serif',
                size: 10,
                weight: '600'
              },
              padding: { bottom: 4 }
            }
          }
        },
        plugins: {
          legend: { display: false },
          tooltip: {
            backgroundColor: 'rgba(24, 24, 27, 0.97)',
            borderColor: '#3f3f46',
            borderWidth: 1,
            titleColor: '#8b9a93',
            bodyColor: '#f3f0e8',
            padding: 10,
            cornerRadius: 10,
            displayColors: false,
            titleFont: {
              family: 'Inter, system-ui, sans-serif',
              size: 11,
              weight: '600'
            },
            bodyFont: {
              family: 'Inter, system-ui, sans-serif',
              size: 12,
              weight: '700'
            },
            callbacks: {
              title: function (items) {
                if (!items.length) return '';
                var entry = list[items[0].dataIndex];
                return 'Move ' + moveNumber(entry) + (entry.san ? ' · ' + entry.san : '');
              },
              label: function (item) {
                var entry = list[item.dataIndex];
                return formatEvalPawns(entry) + (entry.label ? ' · ' + entry.label : '');
              }
            }
          }
        }
      }
    });
  }

  function splitGradient(chart, kind) {
    var area = chart.chartArea;
    var yScale = chart.scales && chart.scales.y;
    if (!area || !yScale || area.bottom <= area.top) {
      return kind === 'line' ? '#9fd3a6' : 'rgba(159, 211, 166, 0.25)';
    }

    var ctx = chart.ctx;
    var top = area.top;
    var bottom = area.bottom;
    var zeroY = yScale.getPixelForValue(0);
    var ratio = Math.max(0, Math.min(1, (zeroY - top) / Math.max(1, bottom - top)));
    var gradient = ctx.createLinearGradient(0, top, 0, bottom);

    if (kind === 'line') {
      gradient.addColorStop(0, '#b3e6bb');
      gradient.addColorStop(ratio, '#9fd3a6');
      gradient.addColorStop(ratio, '#ea7360');
      gradient.addColorStop(1, '#c95b4a');
    } else {
      gradient.addColorStop(0, 'rgba(159, 211, 166, 0.45)');
      gradient.addColorStop(ratio, 'rgba(159, 211, 166, 0.12)');
      gradient.addColorStop(ratio, 'rgba(234, 115, 96, 0.16)');
      gradient.addColorStop(1, 'rgba(234, 115, 96, 0.44)');
    }

    return gradient;
  }

  function showChartMessage(message) {
    var host = panel.querySelector('[data-eval-chart]');
    if (!host) return;
    host.innerHTML = '';
    var note = document.createElement('div');
    note.className = 'eval-chart-loading';
    note.textContent = message;
    host.appendChild(note);
  }

  // -------------------------------------------------------------------------
  // Formatting helpers
  // -------------------------------------------------------------------------

  function formatEvalPawns(entry) {
    if (entry.isMate) {
      var winner = entry.white > 0 ? 'White' : 'Black';
      var moves = MATE_SCORE - Math.abs(entry.raw);
      if (moves <= 0) return 'Checkmate · ' + winner;
      return 'Mate in ' + moves + ' · ' + winner;
    }

    var pawns = entry.white / 100;
    if (Math.abs(pawns) < 0.05) return '0.0';
    return (pawns > 0 ? '+' : '') + pawns.toFixed(1);
  }

  function moveNumber(entry) {
    if (entry.moveLabel) return entry.moveLabel;
    return String(Math.max(1, Math.ceil(entry.ply / 2)));
  }

  function setText(root, selector, value) {
    var el = root.querySelector(selector);
    if (el) el.textContent = value;
  }
})();
