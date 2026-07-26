"""Message bus for inter-agent communication routing."""

from __future__ import annotations

from typing import Callable, Awaitable, Protocol, runtime_checkable

from core.models import AgentMessage, Priority


@runtime_checkable
class MessageReceiver(Protocol):
    """Protocol for objects that can receive messages via the bus."""

    @property
    def callsign(self) -> str: ...

    async def process_message(self, msg: AgentMessage) -> list[AgentMessage]: ...


# Priority weight for ordering: lower value = higher priority (delivered first)
_PRIORITY_ORDER: dict[Priority, int] = {
    Priority.EMERGENCY: 0,
    Priority.URGENT: 1,
    Priority.ROUTINE: 2,
}


class MessageBus:
    """Async routing layer for inter-agent messages.

    Maintains an agent registry and a set of observer callbacks.
    Routes messages by callsign addressing, enforces validation,
    priority ordering, and dispatch depth limits.
    """

    MAX_DISPATCH_DEPTH: int = 25

    def __init__(self) -> None:
        self._agents: dict[str, MessageReceiver] = {}
        self._observers: list[Callable[[AgentMessage], Awaitable[None]]] = []
        self._dispatch_depth: int = 0
        self._pending_replies: list[AgentMessage] = []

    def register(self, agent: MessageReceiver) -> None:
        """Register an agent by its callsign for message routing.

        Args:
            agent: An object implementing the MessageReceiver protocol.
        """
        self._agents[agent.callsign] = agent

    def subscribe(self, observer: Callable[[AgentMessage], Awaitable[None]]) -> None:
        """Subscribe an observer callback to receive copies of all dispatched messages.

        Args:
            observer: An async callable that receives an AgentMessage.
        """
        self._observers.append(observer)

    def _resolve_recipients(self, to: str) -> list[MessageReceiver]:
        """Resolve the TO field into a list of registered agents.

        Supports:
            - "ALL" → all registered agents
            - "CS1,CS2" → comma-separated list of callsigns
            - "CS1" → single callsign

        Unregistered callsigns are silently excluded (caller handles notification).

        Returns:
            List of matching registered agents.
        """
        if to.strip().upper() == "ALL":
            return list(self._agents.values())

        callsigns = [cs.strip() for cs in to.split(",")]
        recipients: list[MessageReceiver] = []
        for cs in callsigns:
            if cs in self._agents:
                recipients.append(self._agents[cs])
        return recipients

    async def dispatch(self, msg: AgentMessage) -> None:
        """Route a message to all matching registered agents.

        Validates the message, enforces depth limits, resolves recipients,
        and delivers in priority order. Notifies observers of all outcomes.

        Args:
            msg: The AgentMessage to dispatch.
        """
        # --- Validation ---
        if not await self._validate_message(msg):
            return

        # --- Depth guard ---
        if self._dispatch_depth >= self.MAX_DISPATCH_DEPTH:
            await self._notify_observers_warning(
                msg,
                "depth-exceeded",
                f"Dispatch depth {self._dispatch_depth} exceeds "
                f"MAX_DISPATCH_DEPTH ({self.MAX_DISPATCH_DEPTH}). Message discarded.",
            )
            return

        # --- Resolve recipients ---
        recipients = self._resolve_recipients(msg.to)

        # Notify observers about unregistered callsigns
        if msg.to.strip().upper() != "ALL":
            callsigns = [cs.strip() for cs in msg.to.split(",")]
            for cs in callsigns:
                if cs not in self._agents:
                    await self._notify_observers_warning(
                        msg,
                        "undeliverable",
                        f"Recipient '{cs}' is not registered. "
                        f"Message discarded for this recipient.",
                    )

        if not recipients:
            return

        # --- Notify observers of the dispatched message ---
        await self._notify_observers(msg)

        # --- Deliver to recipients ---
        self._dispatch_depth += 1
        try:
            for recipient in recipients:
                replies = await recipient.process_message(msg)
                # Queue replies for later dispatch rather than recursive inline dispatch.
                # This prevents runaway echo loops when agents broadcast to ALL.
                if replies:
                    self._pending_replies.extend(replies)
        finally:
            self._dispatch_depth -= 1

        # If we're at the top level (depth back to 0), drain pending replies
        if self._dispatch_depth == 0:
            await self._drain_pending_replies()

    async def _drain_pending_replies(self) -> None:
        """Dispatch queued reply messages one at a time with priority ordering.

        Processes up to 5 total replies per drain cycle to prevent infinite
        loops from chatty agents. Each reply may generate further replies that
        get queued but will be discarded if the limit is reached.
        """
        max_replies_per_cycle = 5
        dispatched = 0
        while self._pending_replies and dispatched < max_replies_per_cycle:
            # Sort by priority and take the highest priority message
            self._pending_replies.sort(
                key=lambda m: _PRIORITY_ORDER.get(m.priority, 2)
            )
            reply = self._pending_replies.pop(0)
            dispatched += 1
            await self._dispatch_no_drain(reply)

        # Silently discard remaining replies to prevent runaway loops
        if self._pending_replies:
            self._pending_replies.clear()

    async def _dispatch_no_drain(self, msg: AgentMessage) -> None:
        """Dispatch a message without triggering the drain loop (used internally)."""
        if not await self._validate_message(msg):
            return

        if self._dispatch_depth >= self.MAX_DISPATCH_DEPTH:
            await self._notify_observers_warning(
                msg,
                "depth-exceeded",
                f"Dispatch depth {self._dispatch_depth} exceeds "
                f"MAX_DISPATCH_DEPTH ({self.MAX_DISPATCH_DEPTH}). Message discarded.",
            )
            return

        recipients = self._resolve_recipients(msg.to)

        if msg.to.strip().upper() != "ALL":
            callsigns = [cs.strip() for cs in msg.to.split(",")]
            for cs in callsigns:
                if cs not in self._agents:
                    await self._notify_observers_warning(
                        msg,
                        "undeliverable",
                        f"Recipient '{cs}' is not registered. "
                        f"Message discarded for this recipient.",
                    )

        if not recipients:
            return

        await self._notify_observers(msg)

        self._dispatch_depth += 1
        try:
            for recipient in recipients:
                replies = await recipient.process_message(msg)
                if replies:
                    self._pending_replies.extend(replies)
        finally:
            self._dispatch_depth -= 1

    async def _validate_message(self, msg: AgentMessage) -> bool:
        """Validate an AgentMessage before dispatch.

        Checks:
            - from_callsign is non-empty
            - to field is non-empty
            - body is non-empty and ≤ 4096 characters
            - priority is a valid Priority enum value

        Returns:
            True if valid, False otherwise (observers are notified on failure).
        """
        errors: list[str] = []

        if not msg.from_callsign or not msg.from_callsign.strip():
            errors.append("from_callsign is empty")

        if not msg.to or not msg.to.strip():
            errors.append("to field is empty")

        if not msg.body:
            errors.append("body is empty")
        elif len(msg.body) > 4096:
            errors.append(f"body exceeds 4096 characters (length: {len(msg.body)})")

        if not isinstance(msg.priority, Priority):
            errors.append(f"invalid priority value: {msg.priority!r}")

        if errors:
            await self._notify_observers_warning(
                msg, "validation-failure", "; ".join(errors)
            )
            return False

        return True

    async def _notify_observers(self, msg: AgentMessage) -> None:
        """Notify all subscribed observers of a dispatched message."""
        for observer in self._observers:
            try:
                await observer(msg)
            except Exception:
                # Observer failures should not break message dispatch
                pass

    async def _notify_observers_warning(
        self, msg: AgentMessage, warning_type: str, detail: str
    ) -> None:
        """Notify observers of a warning condition.

        Creates a synthetic AgentMessage carrying the warning information
        so observers can handle it uniformly.
        """
        warning_msg = AgentMessage(
            from_callsign="MESSAGE_BUS",
            to="OBSERVER",
            body=f"[{warning_type}] {detail}",
            priority=msg.priority,
            timestamp=msg.timestamp,
        )
        for observer in self._observers:
            try:
                await observer(warning_msg)
            except Exception:
                pass
