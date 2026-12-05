def grid_to_fen(grid) -> str:
    matrix = [["" for _ in range(8)] for _ in range(8)]
    files = "abcdefgh"
    piece_map = {
        "wP": "P", "wN": "N", "wB": "B", "wR": "R", "wQ": "Q", "wK": "K",
        "bP": "p", "bN": "n", "bB": "b", "bR": "r", "bQ": "q", "bK": "k"
    }

    for item in grid:
        sq = item.get("square")
        piece = item.get("piece")
        if sq and piece in piece_map:
            file_char = sq[0]
            rank_char = sq[1]
            file_idx = files.index(file_char)
            rank_idx = 8 - int(rank_char)
            matrix[rank_idx][file_idx] = piece_map[piece]

    fen_rows = []
    for row in matrix:
        empty_count = 0
        row_str = ""
        for cell in row:
            if cell == "":
                empty_count += 1
            else:
                if empty_count > 0:
                    row_str += str(empty_count)
                    empty_count = 0
                row_str += cell
        if empty_count > 0:
            row_str += str(empty_count)
        fen_rows.append(row_str)

    return "/".join(fen_rows) + " w KQkq - 0 1"
