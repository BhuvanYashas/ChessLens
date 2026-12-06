(function () {
  var PIECE_NAMES = {
    K: 'wK', Q: 'wQ', R: 'wR', B: 'wB', N: 'wN', P: 'wP',
    k: 'bK', q: 'bQ', r: 'bR', b: 'bB', n: 'bN', p: 'bP'
  };
  var PICKER_ORDER = ['K', 'Q', 'R', 'B', 'N', 'P', 'k', 'q', 'r', 'b', 'n', 'p'];

  var activeSquare = null;
  var activeBoard = null;
  var pickerEl = null;

  function fenToRows(fen) {
    if (!fen) return null;
    var placement = fen.trim().split(/\s+/)[0];
    var rows = placement.split('/');
    if (rows.length !== 8) return null;
    return rows.map(function (row) {
      var cells = [];
      for (var i = 0; i < row.length; i++) {
        var ch = row.charAt(i);
        if (/[1-8]/.test(ch)) {
          for (var j = 0; j < Number(ch); j++) cells.push('');
        } else if (PIECE_NAMES[ch]) {
          cells.push(ch);
        }
      }
      return cells.length === 8 ? cells : null;
    });
  }

  function rowsToFen(rows, originalFen) {
    var placement = rows.map(function (row) {
      var out = '';
      var empty = 0;
      row.forEach(function (ch) {
        if (!ch) {
          empty += 1;
        } else {
          if (empty) { out += empty; empty = 0; }
          out += ch;
        }
      });
      if (empty) out += empty;
      return out;
    }).join('/');

    var parts = (originalFen || '').trim().split(/\s+/);
    parts[0] = placement;
    if (parts.length < 2) parts.push('w', '-', '-', '0', '1');
    return parts.join(' ');
  }

  function pieceSrc(base, piece) {
    var name = PIECE_NAMES[piece];
    if (!name) return '';
    var cleanBase = base.replace(/\/+$/, '');
    return cleanBase + '/' + name + '.png';
  }

  function makePieceImg(base, piece, className) {
    var img = document.createElement('img');
    img.className = className;
    img.src = pieceSrc(base, piece);
    img.alt = PIECE_NAMES[piece];
    img.draggable = false;
    return img;
  }

  function fillSquare(square, piece, base) {
    var existing = square.querySelector('.piece-img');
    if (existing) existing.remove();
    if (piece && PIECE_NAMES[piece]) {
      square.appendChild(makePieceImg(base, piece, 'piece-img'));
    }
  }

  function updateFen(boardEl) {
    if (!boardEl._rows) return;
    var fen = rowsToFen(boardEl._rows, boardEl.getAttribute('data-fen'));
    boardEl.setAttribute('data-fen', fen);

    var fenText = document.getElementById('fenText');
    if (fenText) fenText.textContent = fen;

    var lichess = document.querySelector('a[href*="lichess.org/analysis"]');
    if (lichess) lichess.href = 'https://lichess.org/analysis/' + encodeURIComponent(fen);

    renderBestMove(boardEl);
  }

  function closePicker() {
    if (pickerEl && pickerEl.parentNode) pickerEl.parentNode.removeChild(pickerEl);
    pickerEl = null;
    if (activeSquare) activeSquare.classList.remove('active');
    activeSquare = null;
    activeBoard = null;
  }

  function positionPicker(picker, square) {
    var squareRect = square.getBoundingClientRect();
    var pickerRect = picker.getBoundingClientRect();
    var margin = 8;

    var left = squareRect.left;
    var top = squareRect.bottom + margin;

    if (left + pickerRect.width > window.innerWidth - margin) {
      left = window.innerWidth - pickerRect.width - margin;
    }
    if (left < margin) left = margin;

    if (top + pickerRect.height > window.innerHeight - margin) {
      top = squareRect.top - pickerRect.height - margin;
    }
    if (top < margin) top = margin;

    picker.style.left = left + 'px';
    picker.style.top = top + 'px';
  }

  function setPiece(boardEl, row, col, piece) {
    if (!boardEl._rows) return;
    boardEl._rows[row][col] = piece;

    var base = boardEl.getAttribute('data-piece-url') || '/static/chess/pieces/';
    var square = boardEl.querySelector('.sq[data-row="' + row + '"][data-col="' + col + '"]');
    if (square) fillSquare(square, piece, base);

    updateFen(boardEl);
    closePicker();
  }

  function openPicker(boardEl, square) {
    closePicker();

    var base = boardEl.getAttribute('data-piece-url') || '/static/chess/pieces/';
    var row = Number(square.getAttribute('data-row'));
    var col = Number(square.getAttribute('data-col'));

    var picker = document.createElement('div');
    picker.className = 'piece-picker';
    picker.setAttribute('role', 'dialog');
    picker.setAttribute('aria-label', 'Choose a piece');

    PICKER_ORDER.forEach(function (piece) {
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.title = 'Place ' + PIECE_NAMES[piece];
      btn.setAttribute('aria-label', 'Place ' + PIECE_NAMES[piece]);
      btn.appendChild(makePieceImg(base, piece, ''));
      btn.addEventListener('click', function () {
        setPiece(boardEl, row, col, piece);
      });
      picker.appendChild(btn);
    });

    var clear = document.createElement('button');
    clear.type = 'button';
    clear.className = 'picker-clear';
    clear.textContent = 'Clear square';
    clear.addEventListener('click', function () {
      setPiece(boardEl, row, col, '');
    });
    picker.appendChild(clear);

    document.body.appendChild(picker);
    positionPicker(picker, square);

    pickerEl = picker;
    activeSquare = square;
    activeBoard = boardEl;
    square.classList.add('active');
  }

  function togglePicker(boardEl, square) {
    if (activeSquare === square && pickerEl) {
      closePicker();
      return;
    }
    openPicker(boardEl, square);
  }

  function sideFromFen(fen) {
    var parts = (fen || '').trim().split(/\s+/);
    return parts[1] === 'b' ? 'b' : 'w';
  }

  function rcToSquare(r, c) {
    return 'abcdefgh'.charAt(c) + String(8 - r);
  }

  function squareToRC(sq) {
    var file = sq.charCodeAt(0) - 97;
    var rank = parseInt(sq.charAt(1), 10);
    return { r: 8 - rank, c: file };
  }

  function inBounds(r, c) {
    return r >= 0 && r < 8 && c >= 0 && c < 8;
  }

  function isWhitePiece(piece) { return piece && piece === piece.toUpperCase(); }
  function isBlackPiece(piece) { return piece && piece === piece.toLowerCase(); }
  function isSidePiece(piece, side) { return side === 'w' ? isWhitePiece(piece) : isBlackPiece(piece); }

  function pathClear(rows, r1, c1, r2, c2) {
    var dr = Math.sign(r2 - r1);
    var dc = Math.sign(c2 - c1);
    var r = r1 + dr, c = c1 + dc;
    while (r !== r2 || c !== c2) {
      if (!inBounds(r, c)) return false;
      if (rows[r][c]) return false;
      r += dr; c += dc;
    }
    return true;
  }

  function canPieceReach(rows, piece, r1, c1, r2, c2) {
    var dr = r2 - r1;
    var dc = c2 - c1;
    var adr = Math.abs(dr);
    var adc = Math.abs(dc);
    var lower = piece.toLowerCase();
    if (lower === 'n') return (adr === 2 && adc === 1) || (adr === 1 && adc === 2);
    if (lower === 'k') return Math.max(adr, adc) === 1;
    if (lower === 'b') return adr === adc && adr > 0 && pathClear(rows, r1, c1, r2, c2);
    if (lower === 'r') return (adr === 0 || adc === 0) && (adr + adc > 0) && pathClear(rows, r1, c1, r2, c2);
    if (lower === 'q') return ((adr === adc && adr > 0) || ((adr === 0 || adc === 0) && (adr + adc > 0))) && pathClear(rows, r1, c1, r2, c2);
    return false;
  }

  function parseBestMoveSan(san, rows, fen) {
    if (!san || !rows) return null;
    var clean = san.trim().replace(/[+#?!]+$/g, '');
    if (!clean) return null;
    var side = sideFromFen(fen);
    var isWhite = side === 'w';

    // Castling
    if (/^(O-O-O|0-0-0)$/.test(clean)) {
      if (isWhite) return { from: { r: 7, c: 4 }, to: { r: 7, c: 2 } };
      return { from: { r: 0, c: 4 }, to: { r: 0, c: 2 } };
    }
    if (/^(O-O|0-0)$/.test(clean)) {
      if (isWhite) return { from: { r: 7, c: 4 }, to: { r: 7, c: 6 } };
      return { from: { r: 0, c: 4 }, to: { r: 0, c: 6 } };
    }

    var destMatch = clean.match(/([a-h][1-8])/g);
    if (!destMatch) return null;
    var destSq = destMatch[destMatch.length - 1];
    var dest = squareToRC(destSq);

    var pieceChar = /^[KQRBN]/.test(clean) ? clean.charAt(0) : 'P';
    var piece = isWhite ? pieceChar : pieceChar.toLowerCase();
    var isPawn = pieceChar === 'P';

    // Disambiguation
    var body = clean;
    // Remove promotion
    body = body.replace(/=[QRBN]$/, '');
    // Remove destination
    body = body.slice(0, body.lastIndexOf(destSq)) + body.slice(body.lastIndexOf(destSq) + destSq.length);
    // Remove piece letter
    if (!isPawn) body = body.slice(1);
    // Remove capture marker
    body = body.replace(/x/g, '');
    var disFile = null, disRank = null;
    for (var i = 0; i < body.length; i++) {
      var ch = body.charAt(i);
      if (/[a-h]/.test(ch)) disFile = ch.charCodeAt(0) - 97;
      if (/[1-8]/.test(ch)) disRank = 8 - parseInt(ch, 10);
    }

    var candidates = [];
    if (isPawn) {
      if (disFile !== null) {
        // Capture (including en passant)
        var srcRow = isWhite ? dest.r + 1 : dest.r - 1;
        if (inBounds(srcRow, disFile) && rows[srcRow][disFile] === piece) {
          candidates.push({ r: srcRow, c: disFile });
        }
      } else {
        // Non-capture push
        var oneBack = isWhite ? dest.r + 1 : dest.r - 1;
        var twoBack = isWhite ? dest.r + 2 : dest.r - 2;
        var startRow = isWhite ? 6 : 1;
        if (inBounds(oneBack, dest.c) && rows[oneBack][dest.c] === piece) {
          candidates.push({ r: oneBack, c: dest.c });
        } else if (inBounds(twoBack, dest.c) && twoBack === startRow && rows[twoBack][dest.c] === piece && inBounds(oneBack, dest.c) && !rows[oneBack][dest.c]) {
          candidates.push({ r: twoBack, c: dest.c });
        }
      }
    } else {
      for (var r = 0; r < 8; r++) {
        for (var c = 0; c < 8; c++) {
          if (rows[r][c] !== piece) continue;
          if (disFile !== null && c !== disFile) continue;
          if (disRank !== null && r !== disRank) continue;
          if (canPieceReach(rows, piece, r, c, dest.r, dest.c)) {
            candidates.push({ r: r, c: c });
          }
        }
      }
    }

    if (candidates.length === 1) {
      return { from: candidates[0], to: dest };
    }
    // If ambiguous (rare without full legality), prefer a candidate not on dest
    if (candidates.length > 1) {
      return { from: candidates[0], to: dest };
    }
    return null;
  }

  function drawBestMoveArrow(boardEl, move) {
    // Remove existing
    var old = boardEl.querySelector('.best-move-arrow');
    if (old) old.remove();
    if (!move) return;

    var svgNS = 'http://www.w3.org/2000/svg';
    var svg = document.createElementNS(svgNS, 'svg');
    svg.setAttribute('class', 'best-move-arrow');
    svg.setAttribute('viewBox', '0 0 100 100');
    svg.setAttribute('preserveAspectRatio', 'none');
    svg.setAttribute('aria-hidden', 'true');

    var defs = document.createElementNS(svgNS, 'defs');
    var marker = document.createElementNS(svgNS, 'marker');
    marker.setAttribute('id', 'arrowhead-' + Math.random().toString(36).slice(2, 8));
    marker.setAttribute('markerWidth', '4');
    marker.setAttribute('markerHeight', '4');
    marker.setAttribute('refX', '2.5');
    marker.setAttribute('refY', '2');
    marker.setAttribute('orient', 'auto');
    var poly = document.createElementNS(svgNS, 'polygon');
    poly.setAttribute('points', '0 0, 4 2, 0 4');
    poly.setAttribute('fill', '#9fd3a6');
    marker.appendChild(poly);
    defs.appendChild(marker);
    svg.appendChild(defs);

    var x1 = (move.from.c + 0.5) * 12.5;
    var y1 = (move.from.r + 0.5) * 12.5;
    var x2 = (move.to.c + 0.5) * 12.5;
    var y2 = (move.to.r + 0.5) * 12.5;

    // Shorten line slightly so arrowhead sits nicely
    var dx = x2 - x1;
    var dy = y2 - y1;
    var len = Math.sqrt(dx * dx + dy * dy);
    if (len > 0) {
      var shorten = 2.2;
      x2 = x2 - (dx / len) * shorten;
      y2 = y2 - (dy / len) * shorten;
    }

    var line = document.createElementNS(svgNS, 'line');
    line.setAttribute('x1', x1.toFixed(2));
    line.setAttribute('y1', y1.toFixed(2));
    line.setAttribute('x2', x2.toFixed(2));
    line.setAttribute('y2', y2.toFixed(2));
    line.setAttribute('stroke', '#9fd3a6');
    line.setAttribute('stroke-width', '2.2');
    line.setAttribute('stroke-linecap', 'round');
    line.setAttribute('opacity', '0.9');
    line.setAttribute('marker-end', 'url(#' + marker.getAttribute('id') + ')');
    svg.appendChild(line);

    // Small source dot for clarity
    var dot = document.createElementNS(svgNS, 'circle');
    dot.setAttribute('cx', x1.toFixed(2));
    dot.setAttribute('cy', y1.toFixed(2));
    dot.setAttribute('r', '1.5');
    dot.setAttribute('fill', '#9fd3a6');
    dot.setAttribute('opacity', '0.9');
    svg.appendChild(dot);

    boardEl.appendChild(svg);
  }

  function renderBestMove(boardEl) {
    var san = boardEl.getAttribute('data-best-move') || '';
    if (!san || san === '—') {
      drawBestMoveArrow(boardEl, null);
      return;
    }
    // Only show when board still matches original FEN
    var original = boardEl._originalFen || '';
    var current = boardEl.getAttribute('data-fen') || '';
    if (original && current && original !== current) {
      drawBestMoveArrow(boardEl, null);
      return;
    }
    var move = parseBestMoveSan(san, boardEl._rows, boardEl.getAttribute('data-fen') || '');
    drawBestMoveArrow(boardEl, move);
  }

  function renderBoard(el) {
    var fen = el.getAttribute('data-fen') || '';
    var base = el.getAttribute('data-piece-url') || '/static/chess/pieces/';
    var rows = fenToRows(fen);
    el.innerHTML = '';

    if (!rows || rows.some(function (r) { return r === null; })) {
      el.innerHTML = '<div class="empty" style="grid-column:1/-1;padding:30px">Invalid or missing FEN.</div>';
      return;
    }

    el._rows = rows;
    el._originalFen = fen;

    rows.forEach(function (row, r) {
      row.forEach(function (piece, c) {
        var sq = document.createElement('div');
        var light = (r + c) % 2 === 0;
        sq.className = 'sq square ' + (light ? 'light' : 'dark');
        sq.setAttribute('data-row', String(r));
        sq.setAttribute('data-col', String(c));
        sq.title = 'abcdefgh'.charAt(c) + String(8 - r);

        if (piece && PIECE_NAMES[piece]) {
          sq.appendChild(makePieceImg(base, piece, 'piece-img'));
        }

        el.appendChild(sq);
      });
    });

    if (el._clickHandler) {
      el.removeEventListener('click', el._clickHandler);
    }
    el._clickHandler = function (event) {
      var sq = event.target.closest('.sq');
      if (!sq || !el.contains(sq)) return;
      event.stopPropagation();
      togglePicker(el, sq);
    };
    el.addEventListener('click', el._clickHandler);

    renderBestMove(el);
  }

  document.querySelectorAll('[data-fen-board]').forEach(renderBoard);

  document.addEventListener('click', function (event) {
    if (pickerEl && !pickerEl.contains(event.target)) closePicker();
  });
  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape') closePicker();
  });
  window.addEventListener('resize', closePicker);
  window.addEventListener('scroll', closePicker, true);
})();
