(function () {
  const PIECES = {
    K: '♔', Q: '♕', R: '♖', B: '♗', N: '♘', P: '♙',
    k: '♚', q: '♛', r: '♜', b: '♝', n: '♞', p: '♟'
  };

  function fenToRows(fen) {
    if (!fen) return null;
    const placement = fen.trim().split(/\s+/)[0];
    const rows = placement.split('/');
    if (rows.length !== 8) return null;
    return rows.map((row) => {
      const cells = [];
      for (const ch of row) {
        if (/[1-8]/.test(ch)) {
          for (let i = 0; i < Number(ch); i++) cells.push('');
        } else if (PIECES[ch]) {
          cells.push(ch);
        }
      }
      return cells.length === 8 ? cells : null;
    });
  }

  function renderBoard(el) {
    const fen = el.getAttribute('data-fen') || '';
    const rows = fenToRows(fen);
    el.innerHTML = '';
    if (!rows || rows.some(r => r === null)) {
      el.innerHTML = '<div class="empty" style="grid-column:1/-1;padding:30px">Invalid or missing FEN.</div>';
      return;
    }
    rows.forEach((row, r) => {
      row.forEach((piece, c) => {
        const sq = document.createElement('div');
        const light = (r + c) % 2 === 0;
        sq.className = 'sq ' + (light ? 'light' : 'dark');
        sq.textContent = PIECES[piece] || '';
        sq.title = 'abcdefgh'[c] + String(8 - r);
        el.appendChild(sq);
      });
    });
  }

  document.querySelectorAll('[data-fen-board]').forEach(renderBoard);
})();
