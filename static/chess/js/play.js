/* Play vs Stockfish: chess.js board, engine loop, hints, opening guide. */
(function () {
  'use strict';

  var PIECE_NAMES = {
    K: 'wK', Q: 'wQ', R: 'wR', B: 'wB', N: 'wN', P: 'wP',
    k: 'bK', q: 'bQ', r: 'bR', b: 'bB', n: 'bN', p: 'bP'
  };
  var FILES = 'abcdefgh';
  var ELO_OPTIONS = [800, 1200, 1600, 2000, 2500];
  var FOCUS_MODE_STORAGE_KEY = 'chesslens:focus-mode';

  var boardEl = document.getElementById('playBoard');
  if (!boardEl || typeof window.Chess !== 'function') return;

  var pieceBase = boardEl.getAttribute('data-piece-url') || '/static/chess/pieces/';
  var engineUrl = boardEl.getAttribute('data-engine-url') || '/api/engine-move/';
  var openingUrl = boardEl.getAttribute('data-opening-url') || '/api/opening-guide/';

  var ranksEl = document.getElementById('playRanks');
  var filesEl = document.getElementById('playFiles');
  var turnEl = document.getElementById('playTurn');
  var turnDot = document.getElementById('playTurnDot');
  var sideNote = document.getElementById('playSideNote');
  var colorToggle = document.getElementById('playColorToggle');
  var evalTrack = document.getElementById('playEvalTrack');
  var evalLabel = document.getElementById('playEvalLabel');
  var statusEl = document.getElementById('playEngineStatus');
  var statusText = document.getElementById('playEngineStatusText');
  var hintBtn = document.getElementById('playHintBtn');
  var hintLabel = document.getElementById('playHintLabel');
  var hintNote = document.getElementById('playHintNote');
  var newGameBtn = document.getElementById('playNewGameBtn');
  var flipBtn = document.getElementById('playFlipBtn');
  var focusBtn = document.getElementById('playFocusBtn');
  var difficultyEl = document.getElementById('playDifficulty');
  var moveCounterEl = document.getElementById('playMoveCounter');
  var resignBtn = document.getElementById('playResignBtn');
  var drawBtn = document.getElementById('playDrawBtn');
  var openingPanel = document.getElementById('openingGuidePanel');
  var openingName = document.getElementById('playOpeningName');
  var openingMoves = document.getElementById('playOpeningMoves');
  var toastsEl = document.getElementById('playToasts');

  var gameOverModal = document.getElementById('gameOverModal');
  var gameOverTitle = document.getElementById('gameOverTitle');
  var gameOverSubtitle = document.getElementById('gameOverSubtitle');
  var gameOverIcon = document.getElementById('gameOverIcon');
  var gameOverNote = document.getElementById('gameOverNote');
  var gameOverError = document.getElementById('gameOverError');
  var playAgainBtn = document.getElementById('playAgainBtn');
  var quickReviewBtn = document.getElementById('quickReviewBtn');
  var gameOverCsrf = gameOverModal
    ? gameOverModal.querySelector('input[name="csrfmiddlewaretoken"]')
    : null;
  var importPgnUrl = gameOverModal
    ? (gameOverModal.getAttribute('data-import-url') || '/scans/import-pgn/')
    : '/scans/import-pgn/';
  var historyUrl = gameOverModal
    ? (gameOverModal.getAttribute('data-history-url') || '/scans/')
    : '/scans/';

  var game = new window.Chess();
  var playerColor = 'w';
  var orientation = 'w';
  var selected = null;
  var legalTargets = null;
  var boardCache = null;

  var busy = false;          // engine request in flight
  var animating = false;     // 200ms slide running
  var gameOver = false;
  var hintPending = false;
  var dragSource = null;
  var suppressClickUntil = 0;

  var sessionToken = 0;      // invalidates callbacks after a new game
  var guideSeq = 0;
  var hintSeq = 0;
  var lastGameResult = '1/2-1/2';
  var quickReviewPending = false;
  var modalReturnFocus = null;

  // -------------------------------------------------------------------------
  // Helpers
  // -------------------------------------------------------------------------

  function squareName(row, col) {
    return FILES.charAt(col) + String(8 - row);
  }

  function rcFromSquare(name) {
    if (typeof name !== 'string' || name.length < 2) return null;
    var col = FILES.indexOf(name.charAt(0));
    var rank = Number(name.charAt(1));
    if (col < 0 || !rank) return null;
    return { row: 8 - rank, col: col };
  }

  function displayCoords(name) {
    var rc = rcFromSquare(name);
    if (!rc) return { row: 0, col: 0 };
    if (orientation === 'w') return rc;
    return { row: 7 - rc.row, col: 7 - rc.col };
  }

  function squareEl(name) {
    return boardEl.querySelector('.sq[data-square="' + name + '"]');
  }

  function pieceAt(name) {
    try {
      return game.get(name);
    } catch (err) {
      return null;
    }
  }

  function pieceSrc(piece) {
    var name = PIECE_NAMES[piece];
    if (!name) return '';
    return pieceBase.replace(/\/+$/, '') + '/' + name + '.png';
  }

  function makePieceImg(piece, draggable) {
    var img = document.createElement('img');
    img.className = 'piece-img';
    img.src = pieceSrc(piece);
    img.alt = PIECE_NAMES[piece] || piece;
    img.draggable = !!draggable;
    return img;
  }

  function makeEl(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function turnFromFen(fen) {
    var parts = (fen || '').split(' ');
    return parts[1] === 'b' ? 'b' : 'w';
  }

  function selectedElo() {
    var elo = Number(difficultyEl && difficultyEl.value);
    return ELO_OPTIONS.indexOf(elo) !== -1 ? elo : 1600;
  }

  function updateMoveCounter() {
    if (!moveCounterEl) return;
    var parts = game.fen().split(/\s+/);
    var fullmove = parseInt(parts[5], 10);
    if (!isFinite(fullmove) || fullmove < 1) fullmove = 1;
    moveCounterEl.textContent = 'Move ' + fullmove;
  }

  function legalMovesFrom(square) {
    try {
      return game.moves({ square: square, verbose: true }) || [];
    } catch (err) {
      return [];
    }
  }

  function postJSON(url, payload) {
    return fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'application/json'
      },
      body: JSON.stringify(payload)
    }).then(function (response) {
      if (!response.ok) {
        return response.json().catch(function () { return null; }).then(function (body) {
          var message = body && body.error
            ? body.error
            : 'Request failed (HTTP ' + response.status + ').';
          throw new Error(message);
        });
      }
      return response.json();
    });
  }

  // -------------------------------------------------------------------------
  // Rendering
  // -------------------------------------------------------------------------

  function renderCoordinates() {
    if (ranksEl) {
      ranksEl.innerHTML = '';
      for (var i = 0; i < 8; i++) {
        var rank = orientation === 'w' ? 8 - i : 1 + i;
        ranksEl.appendChild(makeEl('span', '', String(rank)));
      }
    }
    if (filesEl) {
      filesEl.innerHTML = '';
      for (var j = 0; j < 8; j++) {
        var index = orientation === 'w' ? j : 7 - j;
        filesEl.appendChild(makeEl('span', '', FILES.charAt(index)));
      }
    }
  }

  function findKingSquare(color) {
    if (!boardCache) return null;
    for (var row = 0; row < 8; row++) {
      for (var col = 0; col < 8; col++) {
        var cell = boardCache[row][col];
        if (cell && cell.type === 'k' && cell.color === color) {
          return squareName(row, col);
        }
      }
    }
    return null;
  }

  function markCheckedKing() {
    if (!game.in_check()) return;
    var king = findKingSquare(game.turn());
    if (!king) return;
    var square = squareEl(king);
    if (square) square.classList.add('in-check');
  }

  function renderBoard() {
    boardCache = game.board();
    boardEl.setAttribute('data-fen', game.fen());
    selected = null;
    legalTargets = null;
    boardEl.innerHTML = '';

    var rowOrder = orientation === 'w' ? [0, 1, 2, 3, 4, 5, 6, 7] : [7, 6, 5, 4, 3, 2, 1, 0];
    var colOrder = orientation === 'w' ? [0, 1, 2, 3, 4, 5, 6, 7] : [7, 6, 5, 4, 3, 2, 1, 0];
    var movable = !busy && !animating && !gameOver && game.turn() === playerColor;

    rowOrder.forEach(function (row) {
      colOrder.forEach(function (col) {
        var cell = boardCache[row][col];
        var name = squareName(row, col);
        var square = document.createElement('div');
        var light = (row + col) % 2 === 0;

        square.className = 'sq square ' + (light ? 'light' : 'dark');
        square.setAttribute('data-square', name);
        square.setAttribute('data-row', String(row));
        square.setAttribute('data-col', String(col));
        square.title = name;

        if (cell) {
          var piece = cell.color === 'w' ? cell.type.toUpperCase() : cell.type;
          var canDrag = movable && cell.color === playerColor;
          square.appendChild(makePieceImg(piece, canDrag));
        }

        boardEl.appendChild(square);
      });
    });

    renderCoordinates();
    markCheckedKing();
    updateMoveCounter();
    updateTurnUI();
  }

  function updateTurnUI() {
    var turn = game.turn();
    var isPlayer = turn === playerColor;

    turnEl.textContent = (turn === 'w' ? 'White ' : 'Black ');
    var owner = makeEl('span', 'play-turn-owner', isPlayer ? '(you)' : '(Stockfish)');
    turnEl.appendChild(owner);
    if (turnDot) turnDot.classList.toggle('is-black', turn === 'b');

    updateControls();
  }

  function updateControls() {
    var canUseHint = !busy && !animating && !gameOver && !hintPending &&
      game.turn() === playerColor;
    if (hintBtn) hintBtn.disabled = !canUseHint;
    if (hintLabel) hintLabel.textContent = hintPending ? 'Thinking…' : 'Hint';
    if (colorToggle) colorToggle.disabled = busy || animating;
    if (flipBtn) flipBtn.disabled = animating;
    if (resignBtn) resignBtn.disabled = gameOver;
    if (drawBtn) drawBtn.disabled = gameOver;
    boardEl.classList.toggle('is-ended', gameOver);
    boardEl.setAttribute('aria-busy', busy || animating ? 'true' : 'false');
    boardEl.setAttribute('aria-disabled', gameOver ? 'true' : 'false');
  }

  function setStatus(text, state) {
    if (statusText) statusText.textContent = text;
    if (statusEl) statusEl.setAttribute('data-state', state || 'idle');
  }

  function resetEvaluation() {
    if (evalTrack) {
      evalTrack.style.setProperty('--white-pct', '50%');
      evalTrack.setAttribute('aria-label', 'Evaluation 0.00, equal position');
    }
    if (evalLabel) evalLabel.textContent = '0.00';
  }

  function updateEvaluation(data, turn) {
    if (!data) return;
    var cp = (typeof data.eval_cp === 'number' && isFinite(data.eval_cp)) ? data.eval_cp : null;
    var mate = (typeof data.mate_in === 'number' && isFinite(data.mate_in)) ? data.mate_in : null;
    if (cp === null && mate === null) return;

    var whiteCp = cp === null ? null : (turn === 'b' ? -cp : cp);
    var whiteMate = mate === null ? null : (turn === 'b' ? -mate : mate);
    var pct = 50;
    var label = '0.00';
    var detail = 'equal position';

    if (whiteMate !== null) {
      pct = whiteMate > 0 ? 100 : 0;
      label = (whiteMate > 0 ? 'M' : '-M') + String(Math.abs(whiteMate));
      detail = whiteMate > 0
        ? 'White mates in ' + Math.abs(whiteMate)
        : 'Black mates in ' + Math.abs(whiteMate);
    } else if (whiteCp !== null) {
      pct = 100 / (1 + Math.pow(10, -whiteCp / 400));
      pct = Math.max(2, Math.min(98, pct));
      var pawns = whiteCp / 100;
      label = (pawns >= 0 ? '+' : '') + pawns.toFixed(2);
      detail = label + ' for White';
    }

    if (evalTrack) {
      evalTrack.style.setProperty('--white-pct', pct.toFixed(1) + '%');
      evalTrack.setAttribute('aria-label', 'Evaluation ' + label + ', ' + detail);
    }
    if (evalLabel) evalLabel.textContent = label;
  }

  // -------------------------------------------------------------------------
  // Selection + legal move highlights
  // -------------------------------------------------------------------------

  function clearSelection() {
    boardEl.querySelectorAll('.sq.active, .sq.highlight-move, .sq.highlight-capture')
      .forEach(function (square) {
        square.classList.remove('active', 'highlight-move', 'highlight-capture');
        square.removeAttribute('data-legal-move');
      });
    selected = null;
    legalTargets = null;
  }

  function clearDropHighlights() {
    boardEl.querySelectorAll('.sq.drag-over').forEach(function (square) {
      square.classList.remove('drag-over');
    });
  }

  function clearDraggingPieces() {
    boardEl.querySelectorAll('.piece-img.dragging').forEach(function (img) {
      img.classList.remove('dragging');
    });
  }

  function clearHintHighlights() {
    boardEl.querySelectorAll('.sq.hint-source, .sq.hint-target').forEach(function (square) {
      square.classList.remove('hint-source', 'hint-target');
    });
  }

  function clearHint() {
    clearHintHighlights();
    if (hintNote) hintNote.textContent = '';
  }

  function cancelHint() {
    hintSeq += 1;
    hintPending = false;
    clearHint();
    updateControls();
  }

  function selectSquare(name) {
    cancelHint();
    clearSelection();

    selected = name;
    legalTargets = {};
    var square = squareEl(name);
    if (square) square.classList.add('active');

    legalMovesFrom(name).forEach(function (move) {
      if (!move || !move.to) return;
      var isCapture = move.flags.indexOf('c') !== -1 || move.flags.indexOf('e') !== -1;
      var existing = legalTargets[move.to];
      if (!existing) {
        legalTargets[move.to] = { move: move, capture: isCapture };
      } else if (move.promotion === 'q') {
        existing.move = move;
        existing.capture = isCapture;
      }
    });

    Object.keys(legalTargets).forEach(function (dest) {
      var target = squareEl(dest);
      if (!target) return;
      target.classList.add(legalTargets[dest].capture ? 'highlight-capture' : 'highlight-move');
      target.setAttribute('data-legal-move', dest);
    });
  }

  // -------------------------------------------------------------------------
  // Moves + animation
  // -------------------------------------------------------------------------

  function buildSegments(move) {
    var segments = [{
      from: move.from,
      to: move.to,
      piece: move.color === 'w' ? move.piece.toUpperCase() : move.piece
    }];

    if (move.flags.indexOf('k') !== -1) {
      var rank = move.from.charAt(1);
      segments.push({
        from: 'h' + rank,
        to: 'f' + rank,
        piece: move.color === 'w' ? 'R' : 'r'
      });
    } else if (move.flags.indexOf('q') !== -1) {
      var rankQ = move.from.charAt(1);
      segments.push({
        from: 'a' + rankQ,
        to: 'd' + rankQ,
        piece: move.color === 'w' ? 'R' : 'r'
      });
    }

    return segments;
  }

  function markCapturedPiece(move) {
    var capturedSquare = null;
    if (move.flags.indexOf('e') !== -1) {
      capturedSquare = move.to.charAt(0) + move.from.charAt(1);
    } else if (move.flags.indexOf('c') !== -1) {
      capturedSquare = move.to;
    }
    if (!capturedSquare) return;

    var square = squareEl(capturedSquare);
    if (!square) return;
    var img = square.querySelector('.piece-img');
    if (img) img.classList.add('piece-captured');
  }

  function animateMove(segments, done) {
    var duration = 200;
    var reduced = typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    if (!segments.length || reduced) {
      done();
      return;
    }

    var layers = [];
    var finished = false;

    segments.forEach(function (segment) {
      var sourceSquare = squareEl(segment.from);
      var sourceImg = sourceSquare ? sourceSquare.querySelector('.piece-img') : null;
      var from = displayCoords(segment.from);
      var layer = document.createElement('div');
      var img = sourceImg ? sourceImg.cloneNode(true) : makePieceImg(segment.piece, false);

      layer.className = 'move-animation';
      layer.style.left = (from.col * 12.5) + '%';
      layer.style.top = (from.row * 12.5) + '%';

      img.classList.add('move-animation-piece');
      img.draggable = false;
      layer.appendChild(img);
      boardEl.appendChild(layer);
      layers.push(layer);

      if (sourceImg) sourceImg.classList.add('piece-animating');
    });

    function finish() {
      if (finished) return;
      finished = true;
      layers.forEach(function (layer) {
        if (layer.parentNode) layer.parentNode.removeChild(layer);
      });
      done();
    }

    void boardEl.offsetWidth;

    window.requestAnimationFrame(function () {
      layers.forEach(function (layer, index) {
        var segment = segments[index];
        var from = displayCoords(segment.from);
        var to = displayCoords(segment.to);
        var dx = (to.col - from.col) * 100;
        var dy = (to.row - from.row) * 100;

        layer.style.transition = 'transform ' + duration + 'ms cubic-bezier(0.22, 0.61, 0.36, 1)';
        layer.style.transform = 'translate(' + dx + '%, ' + dy + '%)';
      });
    });

    if (layers[0]) {
      layers[0].addEventListener('transitionend', finish, { once: true });
    }
    window.setTimeout(finish, duration + 90);
  }

  function applyMove(from, to, promotion, source) {
    if (animating || gameOver) return null;
    if (source === 'player' && (busy || game.turn() !== playerColor)) return null;
    if (source === 'engine' && game.turn() === playerColor) return null;

    var chosen = null;
    legalMovesFrom(from).forEach(function (move) {
      if (move.to !== to) return;
      if (promotion && move.promotion !== promotion) return;
      if (!chosen || move.promotion === 'q') chosen = move;
    });
    if (!chosen) return null;

    cancelHint();
    clearSelection();
    clearDropHighlights();
    clearDraggingPieces();

    var options = { from: chosen.from, to: chosen.to };
    if (chosen.promotion) options.promotion = chosen.promotion;

    var move;
    try {
      move = game.move(options);
    } catch (err) {
      move = null;
    }
    if (!move) return null;

    var segments = buildSegments(move);
    markCapturedPiece(move);

    var token = sessionToken;
    animating = true;
    updateControls();

    animateMove(segments, function () {
      if (token !== sessionToken) return;
      animating = false;
      renderBoard();

      if (source === 'player') {
        afterPlayerMove();
      } else {
        afterEngineMove();
      }
    });

    return move;
  }

  function parseUci(uci) {
    if (typeof uci !== 'string' || uci.length < 4) return null;
    return {
      from: uci.slice(0, 2),
      to: uci.slice(2, 4),
      promotion: uci.length > 4 ? uci.charAt(4).toLowerCase() : null
    };
  }

  function applyMoveFromUci(uci, source) {
    var parsed = parseUci(uci);
    if (!parsed) return null;
    return applyMove(parsed.from, parsed.to, parsed.promotion, source);
  }

  // -------------------------------------------------------------------------
  // Game flow
  // -------------------------------------------------------------------------

  function afterPlayerMove() {
    requestOpeningGuide();
    if (finishGameIfOver()) return;
    if (game.turn() === playerColor) {
      setStatus('Your move.', 'idle');
      updateControls();
      return;
    }
    requestEngineMove();
  }

  function afterEngineMove() {
    busy = false;
    requestOpeningGuide();
    if (finishGameIfOver()) return;
    setStatus('Your move.', 'idle');
    updateControls();
  }

  function requestEngineMove() {
    if (gameOver) return;
    if (game.turn() === playerColor) {
      setStatus('Your move.', 'idle');
      return;
    }

    var token = sessionToken;
    var requestedFen = game.fen();
    busy = true;
    setStatus('Stockfish is thinking...', 'thinking');
    updateControls();

    postJSON(engineUrl, { fen: requestedFen, elo: selectedElo() }).then(function (data) {
      if (token !== sessionToken) return;
      if (!data || typeof data !== 'object') throw new Error('Empty engine response.');

      if (data.game_over) {
        busy = false;
        gameOver = true;
        clearSelection();
        cancelHint();
        setStatus('Game over', 'over');
        updateControls();
        showGameOverModal(gameOverDetails(data, requestedFen));
        return;
      }

      updateEvaluation(data, turnFromFen(requestedFen));
      if (!data.best_move) throw new Error('No best move returned.');
      if (game.fen() !== requestedFen) throw new Error('Position changed before the reply.');

      var applied = applyMoveFromUci(data.best_move, 'engine');
      if (!applied) throw new Error('The engine returned an illegal move.');
    }).catch(function (err) {
      if (token !== sessionToken) return;
      busy = false;
      setStatus('Engine unavailable — start a new game.', 'error');
      updateControls();
      showToast('Stockfish could not respond. ' + (err && err.message ? err.message : ''), 'error');
    });
  }

  function moveCountText() {
    var plies = 0;
    try {
      plies = game.history().length;
    } catch (err) {
      plies = 0;
    }
    var moves = Math.ceil(plies / 2);
    return moves + (moves === 1 ? ' move' : ' moves');
  }

  function drawDetails(title, subtitle) {
    return {
      title: title,
      subtitle: subtitle,
      icon: '½',
      result: '1/2-1/2',
      tone: 'draw',
      note: 'Game drawn · ' + moveCountText()
    };
  }

  function gameOverDetails(serverData, serverFen) {
    if (game.in_checkmate()) {
      var winner = game.turn() === 'w' ? 'Black' : 'White';
      var playerWon = winner === (playerColor === 'w' ? 'White' : 'Black');
      return {
        title: 'Checkmate!',
        subtitle: winner + ' wins',
        icon: '♚',
        result: winner === 'White' ? '1-0' : '0-1',
        tone: playerWon ? 'win' : 'loss',
        note: (playerWon ? 'You win' : 'Stockfish wins') + ' · ' + moveCountText()
      };
    }
    if (game.in_stalemate()) return drawDetails('Stalemate', 'Draw — no legal moves');
    if (game.in_threefold_repetition()) return drawDetails('Draw', 'Threefold repetition');
    if (game.insufficient_material()) return drawDetails('Draw', 'Insufficient material');
    if (game.in_draw()) return drawDetails('Draw', 'The game is drawn');

    // Fallback for an engine-reported ending that chess.js does not
    // classify locally (for example a draw by the seventy-five-move rule).
    var status = serverData && serverData.status;
    var result = serverData && serverData.result;
    if (status === 'checkmate' || result === '1-0' || result === '0-1') {
      var turn = turnFromFen(serverFen || game.fen());
      var serverWinner = result === '1-0'
        ? 'White'
        : (result === '0-1' ? 'Black' : (turn === 'w' ? 'Black' : 'White'));
      var serverPlayerWon = serverWinner === (playerColor === 'w' ? 'White' : 'Black');
      return {
        title: status === 'checkmate' ? 'Checkmate!' : 'Game Over',
        subtitle: serverWinner + ' wins',
        icon: '♚',
        result: serverWinner === 'White' ? '1-0' : '0-1',
        tone: serverPlayerWon ? 'win' : 'loss',
        note: (serverPlayerWon ? 'You win' : 'Stockfish wins') + ' · ' + moveCountText()
      };
    }
    if (status === 'stalemate') return drawDetails('Stalemate', 'Draw — no legal moves');
    return drawDetails('Game Over', 'The game has ended');
  }

  function resignDetails() {
    var engineColor = playerColor === 'w' ? 'Black' : 'White';
    return {
      title: 'You Resigned',
      subtitle: engineColor + ' wins',
      icon: '⚑',
      result: playerColor === 'w' ? '0-1' : '1-0',
      tone: 'loss',
      note: 'Stockfish wins · ' + moveCountText()
    };
  }

  function drawAgreedDetails() {
    return {
      title: 'Draw',
      subtitle: 'Draw agreed',
      icon: '½',
      result: '1/2-1/2',
      tone: 'draw',
      note: 'Game drawn · ' + moveCountText()
    };
  }

  function showGameOverModal(details) {
    if (!gameOverModal) {
      showToast(details.title + ' — ' + details.subtitle, details.tone === 'loss' ? 'error' : 'info');
      return;
    }

    lastGameResult = details.result || '1/2-1/2';
    if (gameOverTitle) gameOverTitle.textContent = details.title;
    if (gameOverSubtitle) gameOverSubtitle.textContent = details.subtitle;
    if (gameOverIcon) gameOverIcon.textContent = details.icon || '♚';
    if (gameOverNote) gameOverNote.textContent = details.note || '';
    if (gameOverError) {
      gameOverError.textContent = '';
      gameOverError.hidden = true;
    }
    if (quickReviewBtn) {
      quickReviewBtn.disabled = false;
      quickReviewBtn.textContent = 'Quick Review';
    }
    if (playAgainBtn) playAgainBtn.disabled = false;
    quickReviewPending = false;
    gameOverModal.dataset.result = details.tone || 'draw';

    if (!gameOverModal.classList.contains('is-open')) {
      modalReturnFocus = document.activeElement;
    }
    gameOverModal.classList.add('is-open');
    gameOverModal.setAttribute('aria-hidden', 'false');
    document.body.classList.add('play-modal-open');

    window.setTimeout(function () {
      if (playAgainBtn) playAgainBtn.focus();
    }, 100);
  }

  function hideGameOverModal() {
    if (!gameOverModal) return;
    var wasOpen = gameOverModal.classList.contains('is-open');
    gameOverModal.classList.remove('is-open');
    gameOverModal.setAttribute('aria-hidden', 'true');
    document.body.classList.remove('play-modal-open');

    quickReviewPending = false;
    if (gameOverError) {
      gameOverError.textContent = '';
      gameOverError.hidden = true;
    }
    if (quickReviewBtn) {
      quickReviewBtn.disabled = false;
      quickReviewBtn.textContent = 'Quick Review';
    }
    if (playAgainBtn) playAgainBtn.disabled = false;

    if (wasOpen) {
      var target = modalReturnFocus;
      if (!target || target === document.body || !target.offsetParent) {
        target = newGameBtn;
      }
      if (target && typeof target.focus === 'function') {
        try { target.focus(); } catch (err) { /* ignore */ }
      }
    }
    modalReturnFocus = null;
  }

  function showQuickReviewError(message) {
    if (!gameOverError) return;
    gameOverError.textContent = message;
    gameOverError.hidden = false;
  }

  function onQuickReview() {
    if (quickReviewPending) return;

    // Include headers and the result so the exported PGN is valid even if
    // the game ended before the first move.
    game.header('Event', 'ChessLens Quick Review');
    game.header('Site', 'ChessLens');
    game.header('White', playerColor === 'w' ? 'You' : 'Stockfish');
    game.header('Black', playerColor === 'b' ? 'You' : 'Stockfish');
    game.header('Result', lastGameResult);

    var pgn = game.pgn();
    if (!pgn || !pgn.trim()) {
      showQuickReviewError('There is no game to review yet.');
      return;
    }

    var formData = new FormData();
    formData.append('pgn_file', new File([pgn], 'review.pgn', { type: 'text/plain' }));

    var csrfToken = gameOverCsrf ? gameOverCsrf.value : '';
    if (csrfToken) formData.append('csrfmiddlewaretoken', csrfToken);

    quickReviewPending = true;
    if (quickReviewBtn) {
      quickReviewBtn.disabled = true;
      quickReviewBtn.textContent = 'Preparing review…';
    }
    if (playAgainBtn) playAgainBtn.disabled = true;
    if (gameOverError) {
      gameOverError.textContent = '';
      gameOverError.hidden = true;
    }

    fetch(importPgnUrl, {
      method: 'POST',
      body: formData,
      credentials: 'same-origin',
      headers: csrfToken ? { 'X-CSRFToken': csrfToken } : {}
    }).then(function (response) {
      if (!response.ok) {
        throw new Error('Import failed (HTTP ' + response.status + ').');
      }
      window.location.assign(historyUrl);
    }).catch(function (err) {
      quickReviewPending = false;
      if (quickReviewBtn) {
        quickReviewBtn.disabled = false;
        quickReviewBtn.textContent = 'Quick Review';
      }
      if (playAgainBtn) playAgainBtn.disabled = false;
      showQuickReviewError('Could not prepare the review. Please try again.');
    });
  }

  function finishGameIfOver() {
    if (!game.game_over()) return false;

    gameOver = true;
    busy = false;
    animating = false;
    clearSelection();
    cancelHint();

    setStatus('Game over', 'over');
    updateControls();
    showGameOverModal(gameOverDetails());
    return true;
  }

  function endGame(details) {
    if (gameOver) return;

    // Bump the session token so any in-flight engine or hint response is
    // ignored, and mark the game over so input handlers stop immediately.
    gameOver = true;
    busy = false;
    animating = false;
    sessionToken += 1;
    cancelHint();
    clearSelection();
    clearDropHighlights();
    clearDraggingPieces();
    dragSource = null;

    renderBoard();
    setStatus(details.title, 'over');
    updateControls();
    showGameOverModal(details);
  }

  // -------------------------------------------------------------------------
  // Hint
  // -------------------------------------------------------------------------

  function requestHint() {
    if (busy || animating || gameOver || hintPending || game.turn() !== playerColor) return;

    cancelHint();
    var token = sessionToken;
    var seq = hintSeq;
    var requestedFen = game.fen();

    hintPending = true;
    clearSelection();
    if (hintNote) hintNote.textContent = 'Finding a move…';
    updateControls();

    postJSON(engineUrl, { fen: requestedFen, elo: selectedElo() }).then(function (data) {
      if (token !== sessionToken || seq !== hintSeq) return;
      hintPending = false;
      updateControls();

      if (!data || data.game_over) {
        clearHint();
        showToast('No hint available for this position.', 'info');
        return;
      }
      if (game.fen() !== requestedFen) return;

      updateEvaluation(data, turnFromFen(requestedFen));
      var parsed = parseUci(data.best_move);
      var legal = parsed && legalMovesFrom(parsed.from).some(function (move) {
        if (move.to !== parsed.to) return false;
        return !parsed.promotion || move.promotion === parsed.promotion;
      });

      if (!legal) {
        clearHint();
        showToast('No legal hint was found.', 'error');
        return;
      }

      var fromSquare = squareEl(parsed.from);
      var toSquare = squareEl(parsed.to);
      if (fromSquare) fromSquare.classList.add('hint-source');
      if (toSquare) toSquare.classList.add('hint-target');
      if (hintNote) {
        hintNote.textContent = 'Hint: ' + (data.best_move_san || (parsed.from + ' → ' + parsed.to));
      }
    }).catch(function (err) {
      if (token !== sessionToken || seq !== hintSeq) return;
      hintPending = false;
      clearHint();
      updateControls();
      showToast('Hint unavailable. ' + (err && err.message ? err.message : ''), 'error');
    });
  }

  // -------------------------------------------------------------------------
  // Opening guide
  // -------------------------------------------------------------------------

  function resetOpeningGuide() {
    guideSeq += 1;
    if (openingPanel) openingPanel.classList.remove('is-loading');
    if (openingName) openingName.textContent = '—';
    if (!openingMoves) return;
    openingMoves.innerHTML = '';
    openingMoves.appendChild(makeEl(
      'p',
      'opening-empty',
      'Make a move to see the opening and the most popular continuations.'
    ));
  }

  function clampPercent(value) {
    var number = Number(value);
    if (!isFinite(number)) return 0;
    return Math.max(0, Math.min(100, number));
  }

  function percentText(value) {
    return String(Math.round(value * 10) / 10) + '%';
  }

  function renderOpeningMoves(moves) {
    if (!openingMoves) return;
    openingMoves.innerHTML = '';

    var top = (moves || []).slice(0, 3);
    if (!top.length) {
      openingMoves.appendChild(makeEl('p', 'opening-empty', 'No popular continuations for this position.'));
      return;
    }

    top.forEach(function (move, index) {
      if (!move || !move.san) return;

      var white = clampPercent(move.white_win);
      var draw = clampPercent(move.draw);
      var black = clampPercent(move.black_win);

      var row = makeEl('div', 'opening-move');
      var head = makeEl('div', 'opening-move-head');
      head.appendChild(makeEl('span', 'opening-san', String(move.san)));
      head.appendChild(makeEl('span', 'opening-move-meta', '#' + (index + 1)));
      row.appendChild(head);

      var bar = makeEl('div', 'opening-bar');
      bar.setAttribute('role', 'img');
      bar.setAttribute(
        'aria-label',
        'White ' + percentText(white) + ', draw ' + percentText(draw) + ', black ' + percentText(black)
      );

      var whiteBar = makeEl('span', 'opening-bar-white');
      whiteBar.style.width = white + '%';
      var drawBar = makeEl('span', 'opening-bar-draw');
      drawBar.style.width = draw + '%';
      var blackBar = makeEl('span', 'opening-bar-black');
      blackBar.style.width = black + '%';
      bar.appendChild(whiteBar);
      bar.appendChild(drawBar);
      bar.appendChild(blackBar);
      row.appendChild(bar);

      var legend = makeEl('div', 'opening-legend');
      legend.appendChild(makeEl('span', 'is-white', 'W ' + percentText(white)));
      legend.appendChild(makeEl('span', 'is-draw', 'D ' + percentText(draw)));
      legend.appendChild(makeEl('span', 'is-black', 'B ' + percentText(black)));
      row.appendChild(legend);

      openingMoves.appendChild(row);
    });

    if (!openingMoves.children.length) {
      openingMoves.appendChild(makeEl('p', 'opening-empty', 'No popular continuations for this position.'));
    }
  }

  function requestOpeningGuide() {
    var token = sessionToken;
    var seq = ++guideSeq;
    var requestedFen = game.fen();
    if (openingPanel) openingPanel.classList.add('is-loading');

    postJSON(openingUrl, { fen: requestedFen }).then(function (data) {
      // Debug: print the exact JSON response from the opening-guide backend.
      console.log('Opening guide response:', JSON.stringify(data));
      if (token !== sessionToken || seq !== guideSeq) return;
      if (openingPanel) openingPanel.classList.remove('is-loading');

      if (data && (data.opening || (data.top_moves && data.top_moves.length))) {
        if (openingName) {
          openingName.textContent = data.opening || 'Unnamed position';
        }
        renderOpeningMoves(data.top_moves);
        return;
      }

      if (openingName) openingName.textContent = 'Outside the opening book';
      if (openingMoves) {
        openingMoves.innerHTML = '';
        openingMoves.appendChild(makeEl('p', 'opening-empty', 'No opening data for this position.'));
      }
    }).catch(function (err) {
      console.log('Opening guide request failed:', err && err.message ? err.message : err);
      if (token !== sessionToken || seq !== guideSeq) return;
      if (openingPanel) openingPanel.classList.remove('is-loading');
      if (openingName) openingName.textContent = 'Opening guide unavailable';
      if (openingMoves) {
        openingMoves.innerHTML = '';
        openingMoves.appendChild(makeEl('p', 'opening-empty', 'Could not reach the opening book.'));
      }
    });
  }

  // -------------------------------------------------------------------------
  // Toasts
  // -------------------------------------------------------------------------

  function showToast(message, type) {
    if (!toastsEl) return;
    var toast = makeEl('div', 'play-toast is-' + (type || 'info'), message);
    toast.setAttribute('role', 'status');
    toastsEl.appendChild(toast);

    window.setTimeout(function () {
      toast.classList.add('is-out');
      window.setTimeout(function () {
        if (toast.parentNode) toast.parentNode.removeChild(toast);
      }, 220);
    }, 4200);
  }

  // -------------------------------------------------------------------------
  // Events
  // -------------------------------------------------------------------------

  function squareFromEvent(event) {
    var target = event.target;
    if (!target || !target.closest) return null;
    var square = target.closest('.sq');
    if (!square || !boardEl.contains(square)) return null;
    return square;
  }

  function onBoardClick(event) {
    if (Date.now() < suppressClickUntil) return;
    if (busy || animating || gameOver) return;

    var square = squareFromEvent(event);
    if (!square) return;
    if (game.turn() !== playerColor) return;

    var name = square.getAttribute('data-square');
    var piece = pieceAt(name);

    if (selected) {
      if (name === selected) {
        clearSelection();
        return;
      }

      if (legalTargets && legalTargets[name]) {
        var chosen = legalTargets[name].move;
        applyMove(chosen.from, chosen.to, chosen.promotion, 'player');
        return;
      }

      if (piece && piece.color === playerColor) {
        selectSquare(name);
        return;
      }

      clearSelection();
      return;
    }

    if (piece && piece.color === playerColor) selectSquare(name);
  }

  function onDragStart(event) {
    if (busy || animating || gameOver || game.turn() !== playerColor) {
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

    var name = square.getAttribute('data-square');
    var piece = pieceAt(name);
    if (!piece || piece.color !== playerColor) {
      event.preventDefault();
      return;
    }

    dragSource = name;
    suppressClickUntil = Date.now() + 350;

    if (event.dataTransfer) {
      event.dataTransfer.effectAllowed = 'move';
      event.dataTransfer.setData('text/plain', name);
    }

    img.classList.add('dragging');
    clearDropHighlights();
    selectSquare(name);
  }

  function onDragEnd() {
    clearDraggingPieces();
    clearDropHighlights();
    dragSource = null;
  }

  function onDragOver(event) {
    if (!dragSource) return;
    event.preventDefault();
    if (event.dataTransfer) event.dataTransfer.dropEffect = 'move';

    var square = squareFromEvent(event);
    if (!square) {
      clearDropHighlights();
      return;
    }
    if (square.classList.contains('drag-over')) return;

    clearDropHighlights();
    square.classList.add('drag-over');
  }

  function onDragLeave(event) {
    var square = squareFromEvent(event);
    if (!square) return;
    if (event.relatedTarget && square.contains(event.relatedTarget)) return;
    square.classList.remove('drag-over');
  }

  function onDrop(event) {
    event.preventDefault();
    event.stopPropagation();

    var targetSquare = squareFromEvent(event);
    var from = dragSource;
    clearDropHighlights();
    clearDraggingPieces();
    dragSource = null;
    suppressClickUntil = Date.now() + 350;

    if (!targetSquare || !from || busy || animating || gameOver) return;
    if (game.turn() !== playerColor) return;

    var to = targetSquare.getAttribute('data-square');
    if (!to || to === from) return;

    var chosen = null;
    legalMovesFrom(from).forEach(function (move) {
      if (move.to !== to) return;
      if (!chosen || move.promotion === 'q') chosen = move;
    });
    if (!chosen) return;

    applyMove(chosen.from, chosen.to, chosen.promotion, 'player');
  }

  function onKeyDown(event) {
    var modalOpen = gameOverModal && gameOverModal.classList.contains('is-open');
    if (modalOpen) {
      if (event.key === 'Escape' && !quickReviewPending) {
        event.preventDefault();
        hideGameOverModal();
        return;
      }
      if (event.key === 'Tab') {
        var focusables = [playAgainBtn, quickReviewBtn].filter(function (btn) {
          return btn && !btn.disabled;
        });
        if (!focusables.length) return;
        var first = focusables[0];
        var last = focusables[focusables.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
        return;
      }
      return;
    }
    if (event.key === 'Escape') {
      cancelHint();
      clearSelection();
      return;
    }
    if (
      event.key &&
      event.key.toLowerCase() === 'f' &&
      !event.ctrlKey &&
      !event.metaKey &&
      !event.altKey &&
      !event.repeat &&
      !isTypingTarget(event.target)
    ) {
      event.preventDefault();
      toggleFocusMode();
    }
  }

  function isTypingTarget(target) {
    if (!target || !target.tagName) return false;
    var tag = target.tagName;
    return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target.isContentEditable;
  }

  function setFocusMode(active, persist) {
    var wasActive = document.body.classList.contains('focus-mode-active');
    document.body.classList.toggle('focus-mode-active', active);
    if (active && !wasActive) window.scrollTo(0, 0);
    if (focusBtn) {
      focusBtn.setAttribute('aria-pressed', active ? 'true' : 'false');
      var label = focusBtn.querySelector('[data-focus-label]');
      if (label) label.textContent = active ? 'Exit Focus' : 'Focus Mode';
    }
    if (persist) {
      try {
        localStorage.setItem(FOCUS_MODE_STORAGE_KEY, active ? 'on' : 'off');
      } catch (err) {
        /* Storage can be disabled; the page still updates. */
      }
    }
  }

  function readFocusModePreference() {
    try {
      return localStorage.getItem(FOCUS_MODE_STORAGE_KEY) === 'on';
    } catch (err) {
      return false;
    }
  }

  function toggleFocusMode() {
    setFocusMode(!document.body.classList.contains('focus-mode-active'), true);
  }

  function initFocusMode() {
    setFocusMode(readFocusModePreference(), false);
    if (focusBtn) focusBtn.addEventListener('click', toggleFocusMode);
  }

  // -------------------------------------------------------------------------
  // Setup
  // -------------------------------------------------------------------------

  function updateSideUI() {
    var playingWhite = playerColor === 'w';
    if (colorToggle) {
      colorToggle.setAttribute('aria-checked', playingWhite ? 'true' : 'false');
      colorToggle.setAttribute('aria-label', 'Play as White');
    }
    if (sideNote) {
      sideNote.textContent = playingWhite ? 'You are playing White' : 'You are playing Black';
    }
  }

  function resetGame() {
    hideGameOverModal();
    sessionToken += 1;
    hintSeq += 1;
    guideSeq += 1;

    game = new window.Chess();
    orientation = playerColor;
    selected = null;
    legalTargets = null;
    busy = false;
    animating = false;
    gameOver = false;
    hintPending = false;
    dragSource = null;
    suppressClickUntil = 0;
    lastGameResult = '1/2-1/2';
    quickReviewPending = false;

    clearHint();
    resetEvaluation();
    resetOpeningGuide();
    setStatus('Your move.', 'idle');
    updateSideUI();
    renderBoard();

    if (playerColor === 'b') requestEngineMove();
  }

  function onToggleColor() {
    if (busy || animating) return;
    playerColor = playerColor === 'w' ? 'b' : 'w';
    resetGame();
  }

  function onResign() {
    endGame(resignDetails());
  }

  function onOfferDraw() {
    endGame(drawAgreedDetails());
  }

  function onFlipBoard() {
    if (animating) return;
    orientation = orientation === 'w' ? 'b' : 'w';
    renderBoard();
  }

  function bindEvents() {
    boardEl.addEventListener('click', onBoardClick);
    boardEl.addEventListener('dragstart', onDragStart);
    boardEl.addEventListener('dragend', onDragEnd);
    boardEl.addEventListener('dragover', onDragOver);
    boardEl.addEventListener('dragleave', onDragLeave);
    boardEl.addEventListener('drop', onDrop);

    if (hintBtn) hintBtn.addEventListener('click', requestHint);
    if (newGameBtn) newGameBtn.addEventListener('click', resetGame);
    if (flipBtn) flipBtn.addEventListener('click', onFlipBoard);
    if (resignBtn) resignBtn.addEventListener('click', onResign);
    if (drawBtn) drawBtn.addEventListener('click', onOfferDraw);
    if (colorToggle) colorToggle.addEventListener('click', onToggleColor);
    if (playAgainBtn) playAgainBtn.addEventListener('click', resetGame);
    if (quickReviewBtn) quickReviewBtn.addEventListener('click', onQuickReview);
    document.addEventListener('keydown', onKeyDown);
  }

  function init() {
    initFocusMode();
    bindEvents();
    resetGame();
  }

  init();
})();
