(function () {
  'use strict';

  var PIECE_NAMES = {
    K: 'wK', Q: 'wQ', R: 'wR', B: 'wB', N: 'wN', P: 'wP',
    k: 'bK', q: 'bQ', r: 'bR', b: 'bB', n: 'bN', p: 'bP'
  };
  var FOCUS_MODE_STORAGE_KEY = 'chesslens:focus-mode';

  var boardEl = document.getElementById('liveBoard');
  var inputEl = document.getElementById('gameIdInput');
  var watchBtn = document.getElementById('watchLiveBtn');
  var statusEl = document.getElementById('liveStatus');
  var evalEl = document.getElementById('liveEval');
  var bestMoveEl = document.getElementById('liveBestMove');
  var turnEl = document.getElementById('liveTurn');
  var fenEl = document.getElementById('liveFen');
  var gameIdEl = document.getElementById('liveGameId');
  var evalBarTrack = document.getElementById('evalBarTrack');
  var evalLabelEl = document.getElementById('liveEvalLabel');
  var liveGamesGrid = document.getElementById('liveGamesGrid');
  var liveGamesStatus = document.getElementById('liveGamesStatus');
  var refreshLiveGamesBtn = document.getElementById('refreshLiveGamesBtn');
  var focusBtn = document.getElementById('liveFocusBtn');

  if (!boardEl || !inputEl || !watchBtn) return;

  var socket = null;
  var currentGameId = '';
  var LIVE_GAMES_API = '/live/api/live-games/';

  function setStatus(message, kind) {
    if (!statusEl) return;
    statusEl.textContent = message;
    statusEl.className = 'live-status' + (kind ? ' is-' + kind : '');
  }

  function pieceSrc(piece) {
    var name = PIECE_NAMES[piece];
    return name ? '/static/chess/pieces/' + name + '.png' : '';
  }

  function fenToRows(fen) {
    if (!fen) return null;
    var placement = String(fen).trim().split(/\s+/)[0];
    var rows = placement.split('/');
    if (rows.length !== 8) return null;
    var parsed = rows.map(function (row) {
      var cells = [];
      for (var i = 0; i < row.length; i++) {
        var ch = row.charAt(i);
        if (/[1-8]/.test(ch)) {
          for (var j = 0; j < Number(ch); j++) cells.push('');
        } else if (PIECE_NAMES[ch]) {
          cells.push(ch);
        } else {
          return null;
        }
      }
      return cells.length === 8 ? cells : null;
    });
    return parsed.every(function (r) { return r && r.length === 8; }) ? parsed : null;
  }

  function renderBoard(fen) {
    var rows = fenToRows(fen);
    boardEl.innerHTML = '';
    if (!rows) {
      boardEl.innerHTML = '<div class="empty" style="grid-column:1/-1;padding:30px">Waiting for a valid position…</div>';
      return;
    }
    rows.forEach(function (row, r) {
      row.forEach(function (piece, c) {
        var sq = document.createElement('div');
        var light = (r + c) % 2 === 0;
        sq.className = 'sq square ' + (light ? 'light' : 'dark');
        sq.title = 'abcdefgh'.charAt(c) + String(8 - r);
        if (piece && PIECE_NAMES[piece]) {
          var img = document.createElement('img');
          img.className = 'piece-img';
          img.src = pieceSrc(piece);
          img.alt = PIECE_NAMES[piece];
          img.draggable = false;
          sq.appendChild(img);
        }
        boardEl.appendChild(sq);
      });
    });
  }

  function clamp(n, min, max) {
    return Math.max(min, Math.min(max, n));
  }

  function whitePercent(data) {
    var turn = data.turn === 'b' ? 'b' : 'w';
    var mate = (typeof data.mate_in === 'number') ? data.mate_in : null;
    var cp = (typeof data.eval_cp === 'number') ? data.eval_cp : null;

    if (mate !== null) {
      // mate_in is from side-to-move POV (positive = side to move mates)
      var whiteMating = (turn === 'w' && mate > 0) || (turn === 'b' && mate < 0);
      return whiteMating ? 100 : 0;
    }

    if (cp !== null) {
      var whiteCp = (turn === 'b') ? -cp : cp;
      // Lichess-like sigmoid mapping.
      var pct = 50 + 50 * (2 / (1 + Math.exp(-0.00368208 * whiteCp)) - 1);
      return clamp(pct, 2, 98);
    }

    return 50;
  }

  function formatEval(data) {
    if (typeof data.evaluation === 'string' && data.evaluation.trim()) {
      return data.evaluation;
    }
    if (typeof data.mate_in === 'number') {
      return (data.mate_in > 0 ? 'M' + Math.abs(data.mate_in) : '-M' + Math.abs(data.mate_in));
    }
    if (typeof data.eval_cp === 'number') {
      var pawns = data.eval_cp / 100;
      return (pawns >= 0 ? '+' : '') + pawns.toFixed(2);
    }
    return '—';
  }

  function formatEvalLabel(data) {
    var mate = (typeof data.mate_in === 'number') ? data.mate_in : null;
    var cp = (typeof data.eval_cp === 'number') ? data.eval_cp : null;
    var turn = data.turn === 'b' ? 'b' : 'w';

    if (mate !== null) {
      // Show mate from white's perspective.
      var whiteMate = (turn === 'b') ? -mate : mate;
      if (whiteMate === 0) return '0.00';
      return (whiteMate > 0 ? 'M' + Math.abs(whiteMate) : '-M' + Math.abs(whiteMate));
    }
    if (cp !== null) {
      var whiteCp = (turn === 'b') ? -cp : cp;
      var pawns = whiteCp / 100;
      return (pawns >= 0 ? '+' : '') + pawns.toFixed(2);
    }
    return '0.00';
  }

  function updateEvalBar(data) {
    var pct = whitePercent(data);
    if (evalBarTrack) {
      evalBarTrack.style.setProperty('--white-pct', pct.toFixed(2) + '%');
    }
    if (evalLabelEl) {
      evalLabelEl.textContent = formatEvalLabel(data);
    }
  }

  function extractGameId(value) {
    var raw = String(value || '').trim();
    if (!raw) return '';
    // Allow pasting a full Lichess URL.
    var m = raw.match(/lichess\.org\/([A-Za-z0-9]{8,12})/);
    if (m) return m[1].slice(0, 8);
    // Allow raw IDs with extra chars/spaces.
    m = raw.match(/^([A-Za-z0-9]{8,12})/);
    if (m) return m[1].slice(0, 8);
    return raw;
  }

  function setLiveGamesStatus(message, isError) {
    if (!liveGamesStatus) return;
    liveGamesStatus.textContent = message;
    liveGamesStatus.className = 'live-games-status' + (isError ? ' is-error' : '');
  }

  function escapeText(value) {
    if (value == null) return '';
    var s = String(value);
    return s
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
  }

  function playerName(player, fallback) {
    if (!player) return fallback;
    return player.name || player.username || player.id || fallback;
  }

  function playerRating(player) {
    if (!player || player.rating == null || player.rating === '') return '—';
    return String(player.rating);
  }

  function markActiveGameCard(gameId) {
    if (!liveGamesGrid) return;
    var cards = liveGamesGrid.querySelectorAll('[data-game-id]');
    cards.forEach(function (card) {
      var match = card.getAttribute('data-game-id') === gameId;
      card.classList.toggle('is-active', match);
      card.setAttribute('aria-pressed', match ? 'true' : 'false');
    });
  }

  function renderLiveGames(games) {
    if (!liveGamesGrid) return;
    liveGamesGrid.innerHTML = '';

    if (!games || !games.length) {
      setLiveGamesStatus('No live games available right now.', false);
      return;
    }

    setLiveGamesStatus('Showing ' + games.length + ' live game' + (games.length === 1 ? '' : 's') + '. Click a card to watch.', false);

    games.forEach(function (game) {
      var gameId = game.game_id || game.id || game.gameId || '';
      if (!gameId) return;

      var white = game.white || (game.white_name ? { name: game.white_name, rating: game.white_rating } : null);
      var black = game.black || (game.black_name ? { name: game.black_name, rating: game.black_rating } : null);

      // Handle featured-player-only payloads: place featured player on the right side.
      if (!white && !black && game.player_name) {
        var featured = { name: game.player_name, rating: game.rating };
        if (game.color === 'black') black = featured;
        else white = featured;
      }

      var whiteName = playerName(white, 'Unknown');
      var blackName = playerName(black, 'Unknown');
      var whiteRating = playerRating(white);
      var blackRating = playerRating(black);
      var channel = game.channel || 'live';

      var card = document.createElement('button');
      card.type = 'button';
      card.className = 'live-game-card card';
      card.setAttribute('data-game-id', gameId);
      card.setAttribute('aria-pressed', 'false');
      card.setAttribute('aria-label', 'Watch ' + whiteName + ' versus ' + blackName);
      card.innerHTML =
        '<div class="live-game-channel">' + escapeText(channel) + '</div>' +
        '<div class="live-game-matchup">' +
          '<div class="live-game-side is-white">' +
            '<div class="live-game-name">' + escapeText(whiteName) + '</div>' +
            '<div class="live-game-rating">' + escapeText(whiteRating) + '</div>' +
          '</div>' +
          '<div class="live-game-vs">vs</div>' +
          '<div class="live-game-side is-black">' +
            '<div class="live-game-name">' + escapeText(blackName) + '</div>' +
            '<div class="live-game-rating">' + escapeText(blackRating) + '</div>' +
          '</div>' +
        '</div>' +
        '<div class="live-game-id">Game ID: ' + escapeText(gameId) + '</div>';

      card.addEventListener('click', function () {
        inputEl.value = gameId;
        connect(gameId);
      });

      liveGamesGrid.appendChild(card);
    });

    markActiveGameCard(currentGameId);
  }

  function loadLiveGames() {
    if (!liveGamesGrid) return;
    setLiveGamesStatus('Loading live games…', false);
    liveGamesGrid.innerHTML = '';

    fetch(LIVE_GAMES_API, { headers: { 'Accept': 'application/json' } })
      .then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (data) {
          if (!res.ok) {
            var err = (data && data.error) ? data.error : 'Failed to load live games.';
            throw new Error(err);
          }
          return data;
        });
      })
      .then(function (data) {
        var games = (data && Array.isArray(data.games)) ? data.games : [];
        renderLiveGames(games);
      })
      .catch(function (err) {
        console.error('Live games load failed:', err);
        setLiveGamesStatus('Could not load live games. You can still paste a game ID manually.', true);
        if (liveGamesGrid) {
          liveGamesGrid.innerHTML = '<div class="empty" style="grid-column:1/-1;">Live games unavailable right now.</div>';
        }
      });
  }

  function isValidGameId(id) {
    return /^[A-Za-z0-9]{8,12}$/.test(id);
  }

  function closeSocket() {
    if (socket) {
      try {
        socket.onclose = null;
        socket.onerror = null;
        socket.onmessage = null;
        socket.onopen = null;
        socket.close();
      } catch (e) {}
      socket = null;
    }
  }

  function resetReadout(gameId) {
    if (gameIdEl) gameIdEl.textContent = gameId || '—';
    if (evalEl) evalEl.textContent = '—';
    if (bestMoveEl) bestMoveEl.textContent = '—';
    if (turnEl) turnEl.textContent = '—';
    if (fenEl) fenEl.textContent = 'Waiting for position…';
    if (evalLabelEl) evalLabelEl.textContent = '0.00';
    if (evalBarTrack) evalBarTrack.style.setProperty('--white-pct', '50%');
    renderBoard('rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1');
  }

  function connect(gameId) {
    closeSocket();
    currentGameId = gameId;
    resetReadout(gameId);
    markActiveGameCard(gameId);
    setStatus('Connecting to Lichess game ' + gameId + '…', null);

    var scheme = window.location.protocol === 'https:' ? 'wss' : 'ws';
    var wsUrl = scheme + '://' + window.location.host + '/ws/live/' + encodeURIComponent(gameId) + '/';

    try {
      socket = new WebSocket(wsUrl);
    } catch (err) {
      setStatus('Could not open WebSocket connection. Check the game ID and try again.', 'error');
      return;
    }

    socket.onopen = function () {
      if (currentGameId !== gameId) return;
      setStatus('Connected. Waiting for the next delayed position (anti-cheat delay is active)…', 'live');
    };

    socket.onmessage = function (event) {
      if (currentGameId !== gameId) return;
      var data;
      try {
        data = JSON.parse(event.data);
      } catch (e) {
        return;
      }
      if (!data || typeof data !== 'object') return;

      if (data.fen) {
        renderBoard(data.fen);
        if (fenEl) fenEl.textContent = data.fen;
      }

      if (evalEl) evalEl.textContent = formatEval(data);
      if (bestMoveEl) bestMoveEl.textContent = data.best_move_san || data.best_move || '—';
      if (turnEl) {
        var turnLabel = data.turn === 'w' ? 'White' : (data.turn === 'b' ? 'Black' : '—');
        turnEl.textContent = turnLabel;
      }
      if (gameIdEl) gameIdEl.textContent = gameId;

      updateEvalBar(data);
      setStatus('Live update received for game ' + gameId + '.', 'live');
    };

    socket.onerror = function () {
      if (currentGameId !== gameId) return;
      setStatus('Connection error. The game ID may be invalid, or the live stream is unavailable.', 'error');
    };

    socket.onclose = function (event) {
      if (currentGameId !== gameId) return;
      // If we never got a clean close after an error, keep error styling.
      if (statusEl && statusEl.classList.contains('is-error')) return;
      if (event && event.code === 1000) {
        setStatus('Connection closed.', null);
      } else {
        setStatus('Connection closed unexpectedly. Check the game ID and try again.', 'error');
      }
    };
  }

  function handleWatch() {
    var gameId = extractGameId(inputEl.value);
    if (!gameId) {
      setStatus('Please enter a Lichess game ID.', 'error');
      inputEl.focus();
      return;
    }
    if (!isValidGameId(gameId)) {
      setStatus('Invalid game ID. Use an 8-character Lichess game ID (letters/numbers).', 'error');
      inputEl.focus();
      return;
    }
    inputEl.value = gameId;
    connect(gameId);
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

  if (focusBtn) focusBtn.addEventListener('click', toggleFocusMode);
  document.addEventListener('keydown', function (event) {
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
  });
  setFocusMode(readFocusModePreference(), false);

  watchBtn.addEventListener('click', handleWatch);
  inputEl.addEventListener('keydown', function (event) {
    if (event.key === 'Enter') {
      event.preventDefault();
      handleWatch();
    }
  });
  if (refreshLiveGamesBtn) {
    refreshLiveGamesBtn.addEventListener('click', function () {
      loadLiveGames();
    });
  }

  // Initial board.
  resetReadout('');
  setStatus('Idle. Enter a game ID to connect.', null);
  loadLiveGames();
})();
