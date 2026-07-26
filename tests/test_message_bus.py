"""Unit tests for the MessageBus."""

from __future__ import annotations

import pytest
from dataclasses import dataclass

from core.models import AgentMessage, Priority
from core.message_bus import MessageBus, MessageReceiver


@dataclass
class FakeAgent:
    """A minimal agent implementing the MessageReceiver protocol for tests."""

    callsign: str
    received: list[AgentMessage] | None = None
    replies: list[AgentMessage] | None = None

    def __post_init__(self) -> None:
        if self.received is None:
            self.received = []
        if self.replies is None:
            self.replies = []

    async def process_message(self, msg: AgentMessage) -> list[AgentMessage]:
        self.received.append(msg)
        return list(self.replies)


class TestRegister:
    """Tests for MessageBus.register()."""

    def test_register_agent(self) -> None:
        bus = MessageBus()
        agent = FakeAgent(callsign="ALPHA")
        bus.register(agent)
        assert "ALPHA" in bus._agents
        assert bus._agents["ALPHA"] is agent

    def test_register_multiple_agents(self) -> None:
        bus = MessageBus()
        a1 = FakeAgent(callsign="ALPHA")
        a2 = FakeAgent(callsign="BRAVO")
        bus.register(a1)
        bus.register(a2)
        assert len(bus._agents) == 2


class TestSubscribe:
    """Tests for MessageBus.subscribe()."""

    def test_subscribe_observer(self) -> None:
        bus = MessageBus()

        async def observer(msg: AgentMessage) -> None:
            pass

        bus.subscribe(observer)
        assert len(bus._observers) == 1


class TestResolveRecipients:
    """Tests for MessageBus._resolve_recipients()."""

    def test_single_callsign(self) -> None:
        bus = MessageBus()
        agent = FakeAgent(callsign="ALPHA")
        bus.register(agent)
        result = bus._resolve_recipients("ALPHA")
        assert len(result) == 1
        assert result[0] is agent

    def test_comma_list(self) -> None:
        bus = MessageBus()
        a1 = FakeAgent(callsign="ALPHA")
        a2 = FakeAgent(callsign="BRAVO")
        a3 = FakeAgent(callsign="CHARLIE")
        bus.register(a1)
        bus.register(a2)
        bus.register(a3)
        result = bus._resolve_recipients("ALPHA,BRAVO")
        assert len(result) == 2

    def test_all_keyword(self) -> None:
        bus = MessageBus()
        a1 = FakeAgent(callsign="ALPHA")
        a2 = FakeAgent(callsign="BRAVO")
        bus.register(a1)
        bus.register(a2)
        result = bus._resolve_recipients("ALL")
        assert len(result) == 2

    def test_all_case_insensitive(self) -> None:
        bus = MessageBus()
        a1 = FakeAgent(callsign="ALPHA")
        bus.register(a1)
        result = bus._resolve_recipients("all")
        assert len(result) == 1

    def test_unregistered_callsign_excluded(self) -> None:
        bus = MessageBus()
        a1 = FakeAgent(callsign="ALPHA")
        bus.register(a1)
        result = bus._resolve_recipients("UNKNOWN")
        assert len(result) == 0

    def test_mixed_registered_and_unregistered(self) -> None:
        bus = MessageBus()
        a1 = FakeAgent(callsign="ALPHA")
        bus.register(a1)
        result = bus._resolve_recipients("ALPHA,UNKNOWN")
        assert len(result) == 1
        assert result[0] is a1


class TestDispatch:
    """Tests for MessageBus.dispatch()."""

    @pytest.fixture
    def bus_with_agents(self) -> tuple[MessageBus, FakeAgent, FakeAgent]:
        bus = MessageBus()
        a1 = FakeAgent(callsign="ALPHA")
        a2 = FakeAgent(callsign="BRAVO")
        bus.register(a1)
        bus.register(a2)
        return bus, a1, a2

    async def test_dispatch_to_single_recipient(
        self, bus_with_agents: tuple[MessageBus, FakeAgent, FakeAgent]
    ) -> None:
        bus, alpha, bravo = bus_with_agents
        msg = AgentMessage(from_callsign="BRAVO", to="ALPHA", body="Hello")
        await bus.dispatch(msg)
        assert len(alpha.received) == 1
        assert alpha.received[0].body == "Hello"
        assert len(bravo.received) == 0

    async def test_dispatch_to_all(
        self, bus_with_agents: tuple[MessageBus, FakeAgent, FakeAgent]
    ) -> None:
        bus, alpha, bravo = bus_with_agents
        msg = AgentMessage(from_callsign="ALPHA", to="ALL", body="Broadcast")
        await bus.dispatch(msg)
        assert len(alpha.received) == 1
        assert len(bravo.received) == 1

    async def test_dispatch_to_comma_list(
        self, bus_with_agents: tuple[MessageBus, FakeAgent, FakeAgent]
    ) -> None:
        bus, alpha, bravo = bus_with_agents
        msg = AgentMessage(from_callsign="ALPHA", to="ALPHA,BRAVO", body="Both")
        await bus.dispatch(msg)
        assert len(alpha.received) == 1
        assert len(bravo.received) == 1

    async def test_dispatch_notifies_observers(
        self, bus_with_agents: tuple[MessageBus, FakeAgent, FakeAgent]
    ) -> None:
        bus, alpha, bravo = bus_with_agents
        observed: list[AgentMessage] = []

        async def observer(msg: AgentMessage) -> None:
            observed.append(msg)

        bus.subscribe(observer)
        msg = AgentMessage(from_callsign="ALPHA", to="BRAVO", body="Test")
        await bus.dispatch(msg)
        assert len(observed) == 1
        assert observed[0].body == "Test"


class TestValidation:
    """Tests for message validation in dispatch."""

    async def test_empty_body_rejected(self) -> None:
        bus = MessageBus()
        agent = FakeAgent(callsign="ALPHA")
        bus.register(agent)
        warnings: list[AgentMessage] = []

        async def observer(msg: AgentMessage) -> None:
            warnings.append(msg)

        bus.subscribe(observer)
        msg = AgentMessage(from_callsign="ALPHA", to="ALPHA", body="")
        await bus.dispatch(msg)
        assert len(agent.received) == 0
        assert len(warnings) == 1
        assert "validation-failure" in warnings[0].body

    async def test_body_over_4096_rejected(self) -> None:
        bus = MessageBus()
        agent = FakeAgent(callsign="ALPHA")
        bus.register(agent)
        warnings: list[AgentMessage] = []

        async def observer(msg: AgentMessage) -> None:
            warnings.append(msg)

        bus.subscribe(observer)
        msg = AgentMessage(from_callsign="ALPHA", to="ALPHA", body="x" * 4097)
        await bus.dispatch(msg)
        assert len(agent.received) == 0
        assert "validation-failure" in warnings[0].body

    async def test_body_exactly_4096_accepted(self) -> None:
        bus = MessageBus()
        agent = FakeAgent(callsign="ALPHA")
        bus.register(agent)
        msg = AgentMessage(from_callsign="ALPHA", to="ALPHA", body="x" * 4096)
        await bus.dispatch(msg)
        assert len(agent.received) == 1

    async def test_empty_from_callsign_rejected(self) -> None:
        bus = MessageBus()
        agent = FakeAgent(callsign="ALPHA")
        bus.register(agent)
        warnings: list[AgentMessage] = []

        async def observer(msg: AgentMessage) -> None:
            warnings.append(msg)

        bus.subscribe(observer)
        msg = AgentMessage(from_callsign="", to="ALPHA", body="Hello")
        await bus.dispatch(msg)
        assert len(agent.received) == 0
        assert "validation-failure" in warnings[0].body


class TestDepthGuard:
    """Tests for dispatch depth limiting."""

    async def test_depth_guard_prevents_infinite_recursion(self) -> None:
        bus = MessageBus()
        call_count = 0

        @dataclass
        class EchoAgent:
            callsign: str = "ECHO"

            async def process_message(
                self, msg: AgentMessage
            ) -> list[AgentMessage]:
                nonlocal call_count
                call_count += 1
                # Always reply to self, triggering recursion
                return [
                    AgentMessage(
                        from_callsign="ECHO", to="ECHO", body="echo"
                    )
                ]

        echo = EchoAgent()
        bus.register(echo)

        warnings: list[AgentMessage] = []

        async def observer(msg: AgentMessage) -> None:
            warnings.append(msg)

        bus.subscribe(observer)

        msg = AgentMessage(from_callsign="EXTERNAL", to="ECHO", body="start")
        await bus.dispatch(msg)

        # The drain cycle caps at 5 replies per cycle, so recursion is bounded
        # Initial call + up to 5 drained replies = at most 6 calls
        assert call_count <= 7
        # Recursion was effectively prevented (didn't run away)
        assert call_count > 1  # At least the initial + some replies were processed


class TestUnregisteredRecipient:
    """Tests for handling unregistered recipients."""

    async def test_unregistered_recipient_notifies_observers(self) -> None:
        bus = MessageBus()
        agent = FakeAgent(callsign="ALPHA")
        bus.register(agent)
        warnings: list[AgentMessage] = []

        async def observer(msg: AgentMessage) -> None:
            warnings.append(msg)

        bus.subscribe(observer)
        msg = AgentMessage(from_callsign="ALPHA", to="UNKNOWN", body="Hello")
        await bus.dispatch(msg)
        assert len(agent.received) == 0
        undeliverable = [w for w in warnings if "undeliverable" in w.body]
        assert len(undeliverable) == 1

    async def test_partial_delivery_with_mixed_recipients(self) -> None:
        bus = MessageBus()
        agent = FakeAgent(callsign="ALPHA")
        bus.register(agent)
        warnings: list[AgentMessage] = []

        async def observer(msg: AgentMessage) -> None:
            warnings.append(msg)

        bus.subscribe(observer)
        msg = AgentMessage(
            from_callsign="ALPHA", to="ALPHA,UNKNOWN", body="Mixed"
        )
        await bus.dispatch(msg)
        # ALPHA should still receive the message
        assert len(agent.received) == 1
        # Observer should get undeliverable warning for UNKNOWN
        undeliverable = [w for w in warnings if "undeliverable" in w.body]
        assert len(undeliverable) == 1


class TestPriorityOrdering:
    """Tests for priority-based reply ordering."""

    async def test_replies_delivered_in_priority_order(self) -> None:
        """When an agent replies with multiple messages of different priorities,
        they should be dispatched in EMERGENCY > URGENT > ROUTINE order."""
        bus = MessageBus()
        delivery_order: list[Priority] = []

        @dataclass
        class TrackingAgent:
            callsign: str = "TRACKER"

            async def process_message(
                self, msg: AgentMessage
            ) -> list[AgentMessage]:
                delivery_order.append(msg.priority)
                return []

        @dataclass
        class MultiReplyAgent:
            callsign: str = "SENDER"

            async def process_message(
                self, msg: AgentMessage
            ) -> list[AgentMessage]:
                # Reply with messages in reverse priority order
                return [
                    AgentMessage(
                        from_callsign="SENDER",
                        to="TRACKER",
                        body="routine",
                        priority=Priority.ROUTINE,
                    ),
                    AgentMessage(
                        from_callsign="SENDER",
                        to="TRACKER",
                        body="emergency",
                        priority=Priority.EMERGENCY,
                    ),
                    AgentMessage(
                        from_callsign="SENDER",
                        to="TRACKER",
                        body="urgent",
                        priority=Priority.URGENT,
                    ),
                ]

        tracker = TrackingAgent()
        sender = MultiReplyAgent()
        bus.register(tracker)
        bus.register(sender)

        msg = AgentMessage(from_callsign="EXTERNAL", to="SENDER", body="go")
        await bus.dispatch(msg)

        # Tracker should receive messages in priority order
        assert delivery_order == [
            Priority.EMERGENCY,
            Priority.URGENT,
            Priority.ROUTINE,
        ]
