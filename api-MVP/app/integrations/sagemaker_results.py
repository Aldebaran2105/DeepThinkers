"""Read the public, aggregated SageMaker Processing artifacts (not Runtime)."""

import asyncio
import csv
import io
from typing import Annotated, Literal

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.core.config import Settings, settings

EXTERNAL_IDS = frozenset("at co jm lm ln mi pb si sm su".split())
CSV_COLUMNS = ["ID_SEDE", "CLIENTES_ASIGNADOS", "TOTAL_ESTIMADO"]
MAX_BYTES = 64 * 1024
Count = Annotated[int, Field(ge=0, strict=True)]
Verification = Literal["json_csv", "json_only"]


class BranchDemand(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id_sede: str = Field(pattern=r"^[a-z]{2}$")
    clientes_asignados: Count
    total_estimado: Count

    @model_validator(mode="after")
    def validate_counts(self):
        if self.total_estimado > self.clientes_asignados:
            raise ValueError("Branch estimate exceeds cohort")
        return self


class DemandResults(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cohort_size: Annotated[int, Field(gt=0, strict=True)]
    expected_count: Count
    as_of: AwareDatetime = Field(strict=True)
    model_version: str = Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_.-]+$")
    prediction_month: str = Field(pattern=r"^[1-9][0-9]{3}-(0[1-9]|1[0-2])$")
    assignment: Literal["simulated"]
    branches: list[BranchDemand] = Field(min_length=len(EXTERNAL_IDS), max_length=len(EXTERNAL_IDS))

    @model_validator(mode="after")
    def validate_totals(self):
        if {branch.id_sede for branch in self.branches} != EXTERNAL_IDS:
            raise ValueError("Missing, unknown or repeated branch")
        if sum(branch.clientes_asignados for branch in self.branches) != self.cohort_size:
            raise ValueError("Branch cohorts do not reconcile with cohort_size")
        if sum(branch.total_estimado for branch in self.branches) != self.expected_count:
            raise ValueError("Branch estimates do not reconcile with expected_count")
        return self


class ResultsError(Exception):
    """Safe, stable reason code; never expose URLs, response bodies or validation inputs."""


class SourceUnavailable(ResultsError):
    pass


async def _download(client: httpx.AsyncClient, url: str, cfg: Settings, name: str) -> bytes:
    for attempt in range(cfg.sagemaker_results_attempts):
        try:
            async with asyncio.timeout(cfg.sagemaker_results_timeout_seconds):
                async with client.stream("GET", url, follow_redirects=False) as response:
                    response.raise_for_status()
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(body) + len(chunk) > MAX_BYTES:
                            raise ResultsError(f"{name}_too_large")
                        body.extend(chunk)
                    return bytes(body)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in (408, 429) and exc.response.status_code < 500:
                raise SourceUnavailable(f"{name}_unavailable") from None
        except (httpx.RequestError, TimeoutError):
            pass
        if attempt + 1 < cfg.sagemaker_results_attempts:
            await asyncio.sleep(0.25 * 2**attempt)
    raise SourceUnavailable(f"{name}_unavailable")


def parse_csv(body: bytes) -> dict[str, BranchDemand]:
    try:
        reader = csv.reader(io.StringIO(body.decode("utf-8-sig"), newline=""), strict=True)
        if next(reader) != CSV_COLUMNS:
            raise ValueError("Unexpected CSV header")
        branches = {}
        for branch_id, assigned, estimate in reader:
            if not (assigned.isascii() and assigned.isdecimal()
                    and estimate.isascii() and estimate.isdecimal()):
                raise ValueError("Invalid CSV counts")
            if branch_id not in EXTERNAL_IDS or branch_id in branches:
                raise ValueError("Unknown or repeated CSV branch")
            branches[branch_id] = BranchDemand(
                id_sede=branch_id, clientes_asignados=int(assigned), total_estimado=int(estimate)
            )
        if branches.keys() != EXTERNAL_IDS:
            raise ValueError("Missing CSV branches")
        return branches
    except (ValueError, csv.Error, StopIteration):
        raise ResultsError("csv_invalid") from None


async def fetch_results(
    client: httpx.AsyncClient, cfg: Settings = settings
) -> tuple[DemandResults, Verification]:
    # JSON is authoritative: CSV alone cannot supply the month, cutoff or model version.
    body = await _download(client, str(cfg.sagemaker_results_json_url), cfg, "json")
    try:
        results = DemandResults.model_validate_json(body)
    except ValidationError:
        raise ResultsError("json_invalid") from None
    try:
        body = await _download(client, str(cfg.sagemaker_results_csv_url), cfg, "csv")
    except SourceUnavailable:
        return results, "json_only"
    if parse_csv(body) != {branch.id_sede: branch for branch in results.branches}:
        raise ResultsError("json_csv_mismatch")
    return results, "json_csv"
