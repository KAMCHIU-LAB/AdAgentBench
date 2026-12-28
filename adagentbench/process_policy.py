"""Bounded, one-shot JSON exchange with a trusted local policy on POSIX."""

import json
import os
import subprocess
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from math import isfinite
from selectors import EVENT_READ, EVENT_WRITE, DefaultSelector
from time import monotonic

from .environment import Action, Observation
from .recovery import RecoveryAction, RecoveryObservation


PROTOCOL_VERSION = "agent-process-v1"


@dataclass(frozen=True, slots=True)
class Decision:
    action: str
    status: str = "ok"


class _OutputLimit(Exception):
    pass


def _remaining(deadline: float) -> float:
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError
    return remaining


def _exchange(command: tuple[str, ...], request: bytes, limit: int, deadline: float) -> bytes:
    output = bytearray()
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env={}, bufsize=0,
    ) as child:
        try:
            with DefaultSelector() as selector:
                stdin = child.stdin.fileno()
                stdout = child.stdout.fileno()
                os.set_blocking(stdin, False)
                os.set_blocking(stdout, False)
                selector.register(stdin, EVENT_WRITE)
                selector.register(stdout, EVENT_READ)
                pending = memoryview(request)
                while selector.get_map():
                    for key, event in selector.select(_remaining(deadline)):
                        try:
                            if event == EVENT_WRITE:
                                pending = pending[os.write(stdin, pending):]
                                if not pending:
                                    selector.unregister(stdin)
                                    child.stdin.close()
                            else:
                                chunk = os.read(stdout, min(4096, limit - len(output) + 1))
                                if not chunk:
                                    selector.unregister(stdout)
                                output.extend(chunk)
                                if len(output) > limit:
                                    raise _OutputLimit
                        except BlockingIOError:
                            continue
            if child.wait(timeout=_remaining(deadline)) != 0:
                raise OSError("agent exited unsuccessfully")
        finally:
            if child.returncode is None:
                child.kill()
    return bytes(output)


def _unique_members(pairs: list[tuple[str, object]]) -> dict[str, object]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON member")
    return obj


def _reject_constant(token: str) -> None:
    raise ValueError(f"invalid JSON constant: {token}")


class ProcessPolicy:
    """Run one process per decision and apply WAIT on exchange or protocol failure."""

    protocol_version = PROTOCOL_VERSION
    fallback_action = Action.WAIT

    def __init__(
        self, command: Sequence[str], *, timeout_seconds: float = 1.0,
        max_request_bytes: int = 16_384, max_response_bytes: int = 4_096,
    ):
        if os.name != "posix":
            raise RuntimeError("process policies require POSIX pipes")
        if isinstance(command, str) or not command or not all(
            isinstance(arg, str) and "\x00" not in arg for arg in command
        ) or not command[0]:
            raise ValueError("command must be a nonempty argv sequence")
        if not isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be finite and positive")
        if any(type(limit) is not int or limit < 1 for limit in (max_request_bytes, max_response_bytes)):
            raise ValueError("byte limits must be positive integers")
        self.command = tuple(command)
        self.timeout_seconds = timeout_seconds
        self.max_request_bytes = max_request_bytes
        self.max_response_bytes = max_response_bytes

    def configuration(self) -> dict:
        return {
            "argv": self.command,
            "protocol_version": self.protocol_version,
            "timeout_seconds": self.timeout_seconds,
            "max_request_bytes": self.max_request_bytes,
            "max_response_bytes": self.max_response_bytes,
            "fallback_action": self.fallback_action,
        }

    def __call__(self, observation: Observation) -> str:
        return self.decide(observation).action

    def decide(self, observation: Observation) -> Decision:
        actions = tuple(Action)
        if isinstance(observation, RecoveryObservation):
            actions += tuple(RecoveryAction)
        return self._decide(observation, actions)

    def _decide(self, observation, actions: tuple[str, ...]) -> Decision:
        request = (json.dumps({
            "protocol_version": self.protocol_version,
            "observation": asdict(observation),
            "actions": actions,
        }, separators=(",", ":")) + "\n").encode("utf-8")
        if len(request) > self.max_request_bytes:
            return Decision(self.fallback_action, "request_too_large")

        try:
            output = _exchange(
                self.command, request, self.max_response_bytes, monotonic() + self.timeout_seconds,
            )
        except (TimeoutError, subprocess.TimeoutExpired):
            return Decision(self.fallback_action, "timeout")
        except _OutputLimit:
            return Decision(self.fallback_action, "response_too_large")
        except OSError:
            return Decision(self.fallback_action, "process_error")

        try:
            reply = json.loads(output.decode("utf-8"), object_pairs_hook=_unique_members,
                               parse_constant=_reject_constant)
        except (ValueError, RecursionError):
            return Decision(self.fallback_action, "malformed_response")
        if (not isinstance(reply, dict) or reply.keys() != {"protocol_version", "action"}
                or reply["protocol_version"] != self.protocol_version or not isinstance(reply["action"], str)):
            return Decision(self.fallback_action, "malformed_response")
        if reply["action"] not in actions:
            return Decision(self.fallback_action, "invalid_action")
        return Decision(reply["action"])
