"""Unified result contract shared by ChessLens scan pipeline stages."""
from dataclasses import dataclass
from typing import Literal

ScanResultStatus = Literal[
    "success",
    "vision_failed",
    "engine_failed",
    "invalid_input",
]


@dataclass
class ScanResult:
    """One result object returned across scan pipeline stage boundaries.

    Success has `fen` + `analysis` + `error_message=None`. Failures have
    `fen=None`, `analysis=None`, an `error_message`, and which `stage`
    produced the result. `stage` names the pipeline boundary, e.g.
    `input_validation`, `vision`, `fen`, `engine`, `database`, `view`.
    """

    status: ScanResultStatus
    fen: str | None
    analysis: dict | None
    error_message: str | None
    stage: str


def scan_success(fen: str, analysis: dict, stage: str = "engine") -> ScanResult:
    return ScanResult(
        status="success",
        fen=fen,
        analysis=analysis,
        error_message=None,
        stage=stage,
    )


def scan_failure(
    status: ScanResultStatus,
    stage: str,
    error_message: str,
) -> ScanResult:
    # Enforce mutual exclusion at construction: failed results never carry FEN/analysis.
    return ScanResult(
        status=status if status != "success" else "invalid_input",
        fen=None,
        analysis=None,
        error_message=error_message,
        stage=stage,
    )
