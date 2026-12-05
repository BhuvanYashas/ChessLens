(function () {
  var PIECE_NAMES = {
    K: 'wK', Q: 'wQ', R: 'wR', B: 'wB', N: 'wN', P: 'wP',
    k: 'bK', q: 'bQ', r: 'bR', b: 'bB', n: 'bN', p: 'bP'
  };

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

  function pieceSrc(base, piece) {
    var name = PIECE_NAMES[piece];
    if (!name) return '';
    var cleanBase = base.replace(/\/+$/, '');
    return cleanBase + '/' + name + '.png';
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

    rows.forEach(function (row, r) {
      row.forEach(function (piece, c) {
        var sq = document.createElement('div');
        var light = (r + c) % 2 === 0;
        sq.className = 'sq ' + (light ? 'light' : 'dark');
        sq.title = 'abcdefgh'.charAt(c) + String(8 - r);

        if (piece && PIECE_NAMES[piece]) {
          var img = document.createElement('img');
          img.className = 'piece-img';
          img.src = pieceSrc(base, piece);
          img.alt = PIECE_NAMES[piece];
          img.draggable = false;
          img.loading = 'lazy';
          sq.appendChild(img);
        }

        el.appendChild(sq);
      });
    });
  }

  document.querySelectorAll('[data-fen-board]').forEach(renderBoard);
})();
