(function () {
  var PIECE_NAMES = {
    K: 'wK', Q: 'wQ', R: 'wR', B: 'wB', N: 'wN', P: 'wP',
    k: 'bK', q: 'bQ', r: 'bR', b: 'bB', n: 'bN', p: 'bP'
  };
  var PICKER_ORDER = ['K', 'Q', 'R', 'B', 'N', 'P', 'k', 'q', 'r', 'b', 'n', 'p'];

  var activeSquare = null;
  var activeBoard = null;
  var pickerEl = null;
  var pickerDragActive = false;

  // Click-to-move state. `selectedSquare` is the DOM square that owns the
  // legal-move highlights; `selectedRC` mirrors its board indices.
  var selectedSquare = null;
  var selectedBoard = null;
  var selectedRC = null;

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

  function sanitizeCastling(rows, castling) {
    if (!castling || castling === '-') return '-';

    var result = '';
    var whiteKing = rows[7] && rows[7][4] === 'K';
    var blackKing = rows[0] && rows[0][4] === 'k';

    if (whiteKing && rows[7][7] === 'R' && castling.indexOf('K') !== -1) result += 'K';
    if (whiteKing && rows[7][0] === 'R' && castling.indexOf('Q') !== -1) result += 'Q';
    if (blackKing && rows[0][7] === 'r' && castling.indexOf('k') !== -1) result += 'k';
    if (blackKing && rows[0][0] === 'r' && castling.indexOf('q') !== -1) result += 'q';

    return result || '-';
  }

  function rowsToFen(rows, originalFen, resetEnPassant) {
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

    var defaults = ['w', '-', '-', '0', '1'];
    for (var p = parts.length; p < 6; p++) {
      parts.push(defaults[p - 1]);
    }

    parts[2] = sanitizeCastling(rows, parts[2] || '-');
    if (resetEnPassant) parts[3] = '-';
    return parts.join(' ');
  }

  function pieceSrc(base, piece) {
    var name = PIECE_NAMES[piece];
    if (!name) return '';
    var cleanBase = base.replace(/\/+$/, '');
    return cleanBase + '/' + name + '.png';
  }

  function makePieceImg(base, piece, className, draggable) {
    var img = document.createElement('img');
    img.className = className;
    img.src = pieceSrc(base, piece);
    img.alt = PIECE_NAMES[piece];
    img.draggable = !!draggable;
    return img;
  }

  function fillSquare(square, piece, base) {
    var existing = square.querySelector('.piece-img');
    if (existing) existing.remove();
    if (piece && PIECE_NAMES[piece]) {
      square.appendChild(makePieceImg(base, piece, 'piece-img', true));
    }
  }

  function publishFen(boardEl, fen) {
    boardEl.setAttribute('data-fen', fen);

    var fenText = document.getElementById('fenText');
    if (fenText) {
      fenText.textContent = fen;
      fenText.classList.remove('is-empty');
    }

    var lichess = document.querySelector('a[href*="lichess.org/analysis"]');
    if (lichess) lichess.href = 'https://lichess.org/analysis/' + encodeURIComponent(fen);

    renderBestMove(boardEl);
    scheduleBoardAnalysis(boardEl);
  }

  function updateFen(boardEl, resetEnPassant) {
    if (!boardEl._rows) return;
    var fen = rowsToFen(boardEl._rows, boardEl.getAttribute('data-fen'), resetEnPassant);
    publishFen(boardEl, fen);
  }

  function closePicker() {
    if (pickerEl && pickerEl.parentNode) pickerEl.parentNode.removeChild(pickerEl);
    pickerEl = null;
    pickerDragActive = false;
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

    updateFen(boardEl, true);
    initChess(boardEl);
    closePicker();
  }

  function openPicker(boardEl, square) {
    clearSelection();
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
      btn.draggable = true;
      btn.title = 'Drag or click to place ' + PIECE_NAMES[piece];
      btn.setAttribute('aria-label', 'Drag or click to place ' + PIECE_NAMES[piece]);
      btn.appendChild(makePieceImg(base, piece, ''));
      btn.addEventListener('click', function () {
        setPiece(boardEl, row, col, piece);
      });
      btn.addEventListener('dragstart', function (event) {
        if (!event.dataTransfer) {
          event.preventDefault();
          return;
        }
        event.stopPropagation();
        pickerDragActive = true;
        event.dataTransfer.effectAllowed = 'copyMove';
        event.dataTransfer.setData('text/plain', JSON.stringify({
          piece: piece,
          fromPiecePicker: true
        }));
      });
      btn.addEventListener('dragend', function () {
        pickerDragActive = false;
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

  function squareFromEvent(boardEl, event) {
    var target = event.target;
    if (!target || !target.closest) return null;
    var square = target.closest('.sq');
    if (!square || !boardEl.contains(square)) return null;
    return square;
  }

  function clearDropHighlights(boardEl) {
    boardEl.querySelectorAll('.sq.drag-over').forEach(function (square) {
      square.classList.remove('drag-over');
    });
  }

  function clearDraggingPieces(boardEl) {
    boardEl.querySelectorAll('.piece-img.dragging').forEach(function (img) {
      img.classList.remove('dragging');
    });
  }

  function readDragSource(event) {
    try {
      var raw = event.dataTransfer ? event.dataTransfer.getData('text/plain') : '';
      if (!raw) return null;
      var source = JSON.parse(raw);
      if (!source) return null;
      if (source.fromPiecePicker) {
        return PIECE_NAMES[source.piece] ? source : null;
      }
      if (typeof source.row !== 'number' || typeof source.col !== 'number') return null;
      if (!inBounds(source.row, source.col)) return null;
      return source;
    } catch (err) {
      return null;
    }
  }

  function initChess(boardEl) {
    boardEl._chess = null;
    if (typeof window.Chess !== 'function') return null;

    var fen = boardEl.getAttribute('data-fen') || '';
    if (!fen) return null;

    try {
      boardEl._chess = new window.Chess(fen);
    } catch (err) {
      boardEl._chess = null;
    }
    return boardEl._chess;
  }

  function sideToMove(boardEl) {
    if (!boardEl._chess) return null;
    try {
      return boardEl._chess.turn();
    } catch (err) {
      return null;
    }
  }

  function squareEl(boardEl, row, col) {
    return boardEl.querySelector('.sq[data-row="' + row + '"][data-col="' + col + '"]');
  }

  function clearMoveHighlights(boardEl) {
    boardEl.querySelectorAll('.sq.highlight-move, .sq.highlight-capture').forEach(function (square) {
      square.classList.remove('highlight-move', 'highlight-capture');
      square.removeAttribute('data-legal-move');
    });
    boardEl._legalTargets = null;
  }

  function clearSelection(restoreBestMove) {
    var board = selectedBoard;
    if (board) clearMoveHighlights(board);
    if (selectedSquare) selectedSquare.classList.remove('active');
    selectedSquare = null;
    selectedBoard = null;
    selectedRC = null;

    if (restoreBestMove && board) renderBestMove(board);
  }

  function showLegalMoves(boardEl, row, col) {
    if (!boardEl._chess) return;

    var moves = [];
    try {
      moves = boardEl._chess.moves({ square: rcToSquare(row, col), verbose: true }) || [];
    } catch (err) {
      moves = [];
    }

    // A destination can have several entries (promotion pieces). Keep one
    // highlight per square, preferring the queen for click-to-move.
    var targets = {};
    moves.forEach(function (move) {
      if (!move || !move.to) return;
      var isCapture = move.flags.indexOf('c') !== -1 || move.flags.indexOf('e') !== -1;
      var existing = targets[move.to];
      if (!existing) {
        targets[move.to] = { move: move, capture: isCapture };
      } else if (move.promotion === 'q') {
        existing.move = move;
      }
    });

    Object.keys(targets).forEach(function (name) {
      var dest = squareToRC(name);
      if (!inBounds(dest.r, dest.c)) return;
      var square = squareEl(boardEl, dest.r, dest.c);
      if (!square) return;

      square.classList.add(targets[name].capture ? 'highlight-capture' : 'highlight-move');
      square.setAttribute('data-legal-move', name);
    });

    boardEl._legalTargets = targets;
  }

  function selectSquare(boardEl, square, row, col) {
    clearSelection();
    closePicker();

    selectedSquare = square;
    selectedBoard = boardEl;
    selectedRC = { row: row, col: col };

    square.classList.add('active');
    drawBestMoveArrow(boardEl, null);
    showLegalMoves(boardEl, row, col);
  }

  function markCapturedPieces(boardEl, move) {
    if (!move || !move.flags) return;

    var to = squareToRC(move.to);
    var from = squareToRC(move.from);
    var captured = [];

    if (move.flags.indexOf('e') !== -1) {
      // En passant: the captured pawn sits beside the destination.
      captured.push({ row: from.r, col: to.c });
    } else if (move.flags.indexOf('c') !== -1) {
      captured.push({ row: to.r, col: to.c });
    }

    captured.forEach(function (pos) {
      var square = squareEl(boardEl, pos.row, pos.col);
      if (!square) return;
      var img = square.querySelector('.piece-img');
      if (img) img.classList.add('piece-captured');
    });
  }

  function buildAnimationSegments(boardEl, from, to, move) {
    var segments = [];
    var piece = boardEl._rows[from.r] ? boardEl._rows[from.r][from.c] : '';

    if (piece) {
      segments.push({
        fromRow: from.r,
        fromCol: from.c,
        toRow: to.r,
        toCol: to.c,
        piece: piece
      });
    }

    // Slide the rook too when castling.
    if (move && move.flags) {
      var rookPiece = from.r === 7 ? 'R' : 'r';
      if (move.flags.indexOf('k') !== -1) {
        segments.push({ fromRow: from.r, fromCol: 7, toRow: from.r, toCol: 5, piece: rookPiece });
      } else if (move.flags.indexOf('q') !== -1) {
        segments.push({ fromRow: from.r, fromCol: 0, toRow: from.r, toCol: 3, piece: rookPiece });
      }
    }

    return segments;
  }

  function hideAnimatedSources(boardEl, segments) {
    segments.forEach(function (segment) {
      var square = squareEl(boardEl, segment.fromRow, segment.fromCol);
      if (!square) return;
      var img = square.querySelector('.piece-img');
      if (img) img.classList.add('piece-animating');
    });
  }

  function animateMove(boardEl, segments, done) {
    var duration = 200;
    var reduced = typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    if (!segments.length || reduced) {
      done();
      return;
    }

    var layers = [];
    var finished = false;
    boardEl._animating = true;

    segments.forEach(function (segment) {
      var sourceSquare = squareEl(boardEl, segment.fromRow, segment.fromCol);
      var sourceImg = sourceSquare ? sourceSquare.querySelector('.piece-img') : null;
      var layer = document.createElement('div');
      var img;

      layer.className = 'move-animation';
      layer.style.left = (segment.fromCol * 12.5) + '%';
      layer.style.top = (segment.fromRow * 12.5) + '%';

      if (sourceImg) {
        img = sourceImg.cloneNode(true);
      } else {
        img = makePieceImg(
          boardEl.getAttribute('data-piece-url') || '/static/chess/pieces/',
          segment.piece,
          'piece-img',
          false
        );
      }
      img.classList.add('move-animation-piece');
      img.draggable = false;

      layer.appendChild(img);
      boardEl.appendChild(layer);
      layers.push(layer);
    });

    hideAnimatedSources(boardEl, segments);

    function finish() {
      if (finished) return;
      finished = true;
      layers.forEach(function (layer) {
        if (layer.parentNode) layer.parentNode.removeChild(layer);
      });
      boardEl._animating = false;
      done();
    }

    // Force layout so the transition begins at the source square.
    void boardEl.offsetWidth;

    window.requestAnimationFrame(function () {
      layers.forEach(function (layer, index) {
        var segment = segments[index];
        var dx = (segment.toCol - segment.fromCol) * 100;
        var dy = (segment.toRow - segment.fromRow) * 100;
        layer.style.transition = 'transform ' + duration + 'ms cubic-bezier(0.22, 0.61, 0.36, 1)';
        layer.style.transform = 'translate(' + dx + '%, ' + dy + '%)';
      });
    });

    if (layers[0]) {
      layers[0].addEventListener('transitionend', finish, { once: true });
    }
    window.setTimeout(finish, duration + 90);
  }

  function applyFinalFen(boardEl, fen, rows) {
    boardEl._rows = rows || fenToRows(fen);
    // Seed the metadata (side to move, castling, clocks) from chess.js so
    // updateFen() rebuilds exactly the FEN chess.js produced.
    boardEl.setAttribute('data-fen', fen);
    updateFen(boardEl);
    renderBoard(boardEl);
  }

  function executeChessMove(boardEl, move) {
    var chess = boardEl._chess;
    if (!chess || !move) return;

    var from = squareToRC(move.from);
    var to = squareToRC(move.to);
    var segments = buildAnimationSegments(boardEl, from, to, move);

    markCapturedPieces(boardEl, move);

    var applied = null;
    try {
      applied = chess.move({
        from: move.from,
        to: move.to,
        promotion: move.promotion || 'q'
      });
    } catch (err) {
      applied = null;
    }

    if (!applied) {
      executeFreeMove(boardEl, from.r, from.c, to.r, to.c);
      return;
    }

    var finalFen = chess.fen();
    var finalRows = fenToRows(finalFen);

    animateMove(boardEl, segments, function () {
      applyFinalFen(boardEl, finalFen, finalRows);
    });
  }

  function executeFreeMove(boardEl, fromRow, fromCol, toRow, toCol) {
    var piece = boardEl._rows[fromRow][fromCol];
    if (!piece) return;

    var segments = [{
      fromRow: fromRow,
      fromCol: fromCol,
      toRow: toRow,
      toCol: toCol,
      piece: piece
    }];

    var target = squareEl(boardEl, toRow, toCol);
    if (target) {
      var captured = target.querySelector('.piece-img');
      if (captured) captured.classList.add('piece-captured');
    }

    animateMove(boardEl, segments, function () {
      boardEl._rows[fromRow][fromCol] = '';
      boardEl._rows[toRow][toCol] = piece;

      updateFen(boardEl, true);
      renderBoard(boardEl);
    });
  }

  function requestMove(boardEl, fromRow, fromCol, toRow, toCol) {
    if (!boardEl._rows || boardEl._animating) return;
    if (!inBounds(fromRow, fromCol) || !inBounds(toRow, toCol)) return;
    if (fromRow === toRow && fromCol === toCol) return;

    var piece = boardEl._rows[fromRow][fromCol];
    if (!piece) return;

    var fromSq = rcToSquare(fromRow, fromCol);
    var toSq = rcToSquare(toRow, toCol);
    var legalMoves = [];

    if (boardEl._chess) {
      try {
        legalMoves = boardEl._chess.moves({ square: fromSq, verbose: true }).filter(function (move) {
          return move.to === toSq;
        });
      } catch (err) {
        legalMoves = [];
      }
    }

    clearSelection();
    closePicker();
    drawBestMoveArrow(boardEl, null);

    if (legalMoves.length) {
      var chosen = legalMoves[0];
      legalMoves.forEach(function (move) {
        if (move.promotion === 'q') chosen = move;
      });
      executeChessMove(boardEl, chosen);
      return;
    }

    // This is an editor as much as a board: allow corrections that chess.js
    // rejects (for example moving a piece that is not on the side to move).
    executeFreeMove(boardEl, fromRow, fromCol, toRow, toCol);
  }

  function formatAnalysisEval(analysis) {
    if (analysis.mate_in !== null && analysis.mate_in !== undefined) {
      return analysis.mate_in > 0
        ? 'Mate in ' + Math.abs(analysis.mate_in)
        : 'Mated in ' + Math.abs(analysis.mate_in);
    }
    if (analysis.eval_cp !== null && analysis.eval_cp !== undefined) {
      var pawns = analysis.eval_cp / 100;
      return (pawns >= 0 ? '+' : '') + pawns.toFixed(2);
    }
    return '—';
  }

  function applyBoardAnalysis(boardEl, analysis, fen) {
    var bestMove = analysis.best_move_san || '';
    boardEl.setAttribute('data-best-move', bestMove);
    boardEl._originalFen = fen;
    renderBestMove(boardEl);

    var bestValue = document.querySelector('[data-analysis-best-move]');
    if (bestValue) bestValue.textContent = bestMove || '—';

    var evalValue = document.querySelector('[data-analysis-evaluation]');
    if (evalValue) evalValue.textContent = formatAnalysisEval(analysis);

    var turnValue = document.querySelector('[data-analysis-turn]');
    if (turnValue) {
      turnValue.textContent = analysis.turn === 'b'
        ? 'Black'
        : (analysis.turn === 'w' ? 'White' : '—');
    }
  }

  function scheduleBoardAnalysis(boardEl) {
    var url = boardEl.getAttribute('data-analyze-url');
    if (!url || typeof window.fetch !== 'function') return;

    var fen = boardEl.getAttribute('data-fen') || '';
    if (!fen) return;

    // A manual setup may be incomplete (for example only one king has
    // been placed). Stockfish rejects those positions, so wait until both
    // kings exist before requesting analysis.
    var placement = fen.split(/\s+/)[0] || '';
    if (placement.indexOf('K') === -1 || placement.indexOf('k') === -1) return;

    if (boardEl._analysisTimer) {
      window.clearTimeout(boardEl._analysisTimer);
    }

    boardEl._analysisTimer = window.setTimeout(function () {
      boardEl._analysisTimer = null;

      if (boardEl._analysisController) {
        try { boardEl._analysisController.abort(); } catch (err) { /* already finished */ }
        boardEl._analysisController = null;
      }

      var controller = null;
      if (typeof window.AbortController === 'function') {
        controller = new window.AbortController();
        boardEl._analysisController = controller;
      }

      var request = {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ fen: fen })
      };
      if (controller) request.signal = controller.signal;

      window.fetch(url, request)
        .then(function (response) {
          if (!response.ok) throw new Error('Analysis request failed');
          return response.json();
        })
        .then(function (analysis) {
          if (boardEl.getAttribute('data-fen') !== fen) return;
          if (boardEl._analysisController === controller) {
            boardEl._analysisController = null;
          }
          applyBoardAnalysis(boardEl, analysis || {}, fen);
        })
        .catch(function (error) {
          if (error && error.name === 'AbortError') return;
        });
    }, 500);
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

  function bindBoardEvents(boardEl) {
    if (boardEl._boardHandlers) {
      Object.keys(boardEl._boardHandlers).forEach(function (type) {
        boardEl.removeEventListener(type, boardEl._boardHandlers[type]);
      });
    }

    var handlers = {
      click: function (event) {
        if (boardEl._animating) return;
        if (Date.now() < (boardEl._suppressClickUntil || 0)) return;

        var square = squareFromEvent(boardEl, event);
        if (!square) return;
        event.stopPropagation();

        var row = Number(square.getAttribute('data-row'));
        var col = Number(square.getAttribute('data-col'));
        var piece = boardEl._rows && boardEl._rows[row] ? boardEl._rows[row][col] : '';
        var turn = sideToMove(boardEl);

        // Shift-click is the explicit editor gesture.
        if (event.shiftKey) {
          event.preventDefault();
          clearSelection(true);
          togglePicker(boardEl, square);
          return;
        }

        if (selectedSquare && selectedBoard === boardEl) {
          if (selectedRC && selectedRC.row === row && selectedRC.col === col) {
            clearSelection(true);
            return;
          }

          if (square.classList.contains('highlight-move') ||
              square.classList.contains('highlight-capture')) {
            requestMove(boardEl, selectedRC.row, selectedRC.col, row, col);
            return;
          }

          if (piece && turn && isSidePiece(piece, turn)) {
            selectSquare(boardEl, square, row, col);
            return;
          }

          // A click elsewhere cancels the selection; a second click then
          // opens the piece editor.
          clearSelection(true);
          return;
        }

        if (piece && turn && isSidePiece(piece, turn)) {
          selectSquare(boardEl, square, row, col);
          return;
        }

        // Empty squares and opponent pieces stay click-to-edit.
        clearSelection(true);
        togglePicker(boardEl, square);
      },
      dblclick: function (event) {
        if (boardEl._animating) return;
        var square = squareFromEvent(boardEl, event);
        if (!square) return;

        event.preventDefault();
        event.stopPropagation();
        clearSelection(true);
        openPicker(boardEl, square);
      },
      dragstart: function (event) {
        if (boardEl._animating) {
          event.preventDefault();
          return;
        }

        var target = event.target;
        var img = target && target.closest ? target.closest('.piece-img') : null;
        if (!img) {
          event.preventDefault();
          return;
        }

        var square = img.closest('.sq');
        if (!square || !boardEl.contains(square)) {
          event.preventDefault();
          return;
        }

        var row = Number(square.getAttribute('data-row'));
        var col = Number(square.getAttribute('data-col'));
        if (!boardEl._rows || !boardEl._rows[row] || !boardEl._rows[row][col]) {
          event.preventDefault();
          return;
        }

        boardEl._dragSource = { row: row, col: col };
        boardEl._suppressClickUntil = Date.now() + 350;

        if (event.dataTransfer) {
          event.dataTransfer.effectAllowed = 'move';
          event.dataTransfer.setData('text/plain', JSON.stringify({ row: row, col: col }));
        }

        img.classList.add('dragging');
        clearSelection();
        closePicker();
        drawBestMoveArrow(boardEl, null);
        clearDropHighlights(boardEl);
      },
      dragend: function () {
        clearDraggingPieces(boardEl);
        clearDropHighlights(boardEl);
        boardEl._dragSource = null;
      },
      dragover: function (event) {
        event.preventDefault();
        if (event.dataTransfer) event.dataTransfer.dropEffect = 'move';

        var square = squareFromEvent(boardEl, event);
        if (!square) {
          clearDropHighlights(boardEl);
          return;
        }

        if (!square.classList.contains('drag-over')) {
          clearDropHighlights(boardEl);
          square.classList.add('drag-over');
        }
      },
      dragleave: function (event) {
        var square = squareFromEvent(boardEl, event.target);
        if (!square) return;
        if (event.relatedTarget && square.contains(event.relatedTarget)) return;
        square.classList.remove('drag-over');
      },
      drop: function (event) {
        event.preventDefault();
        event.stopPropagation();

        var square = squareFromEvent(boardEl, event);
        if (!square) return;

        var source = readDragSource(event) || boardEl._dragSource;
        var toRow = Number(square.getAttribute('data-row'));
        var toCol = Number(square.getAttribute('data-col'));

        clearDropHighlights(boardEl);
        clearDraggingPieces(boardEl);
        boardEl._dragSource = null;
        boardEl._suppressClickUntil = Date.now() + 350;

        if (!source) return;
        if (source.fromPiecePicker) {
          setPiece(boardEl, toRow, toCol, source.piece);
          return;
        }
        requestMove(boardEl, Number(source.row), Number(source.col), toRow, toCol);
      }
    };

    boardEl._boardHandlers = handlers;
    Object.keys(handlers).forEach(function (type) {
      boardEl.addEventListener(type, handlers[type]);
    });
  }

  function renderBoard(el) {
    if (selectedBoard === el) clearSelection();

    var fen = el.getAttribute('data-fen') || '';
    var base = el.getAttribute('data-piece-url') || '/static/chess/pieces/';
    var rows = fenToRows(fen);
    el.innerHTML = '';

    // If FEN is missing/invalid, fall back to an empty 8x8 board so the user
    // can manually place pieces with the editor instead of seeing an error.
    if (!rows || rows.some(function (r) { return r === null; })) {
      fen = '8/8/8/8/8/8/8/8 w - - 0 1';
      el.setAttribute('data-fen', fen);
      rows = fenToRows(fen);
      var fenText = document.getElementById('fenText');
      if (fenText && !fenText.textContent.trim()) fenText.textContent = fen;
    }

    el._rows = rows;
    if (typeof el._originalFen !== 'string') {
      el._originalFen = fen;
    }

    rows.forEach(function (row, r) {
      row.forEach(function (piece, c) {
        var sq = document.createElement('div');
        var light = (r + c) % 2 === 0;
        sq.className = 'sq square ' + (light ? 'light' : 'dark');
        sq.setAttribute('data-row', String(r));
        sq.setAttribute('data-col', String(c));
        sq.title = 'abcdefgh'.charAt(c) + String(8 - r);

        if (piece && PIECE_NAMES[piece]) {
          sq.appendChild(makePieceImg(base, piece, 'piece-img', true));
        }

        el.appendChild(sq);
      });
    });

    bindBoardEvents(el);
    initChess(el);

    renderBestMove(el);
  }

  document.querySelectorAll('[data-fen-board]').forEach(renderBoard);

  document.addEventListener('click', function (event) {
    if (pickerEl && !pickerEl.contains(event.target)) closePicker();
    if (selectedSquare) {
      var target = event.target;
      var insideBoard = target && target.closest && target.closest('.board');
      if (!insideBoard) clearSelection(true);
    }
  });
  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape') {
      closePicker();
      clearSelection(true);
    }
  });
  window.addEventListener('resize', closePicker);
  window.addEventListener('scroll', function () {
    if (!pickerDragActive) closePicker();
  }, true);
})();
