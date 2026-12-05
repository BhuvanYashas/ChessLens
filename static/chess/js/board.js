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

    el.addEventListener('click', function (event) {
      var sq = event.target.closest('.sq');
      if (!sq || !el.contains(sq)) return;
      event.stopPropagation();
      togglePicker(el, sq);
    });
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
