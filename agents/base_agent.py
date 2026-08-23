"""Base agent class wrapping LangGraph's create_react_agent."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.prebuilt import create_react_agent

from core.models import AgentMessage, Priority

logger = logging.getLogger(__name__)

# Known agent callsigns for fallback routing decisions
_KNOWN_AGENT_CALLSIGNS = {"COMMANDER", "COPILOT", "NAVIGATOR", "LOADMASTER", "ATC", "ALL"}

# Instructions prepended to every agent's system prompt to ensure proper message formatting
_MESSAGE_FORMAT_INSTRUCTIONS = """You are {callsign}, the {role} in a multi-agent crew simulation.

FORMAT: You MUST format ALL responses using this EXACT header format:

FROM: {callsign}
TO: <recipient_callsign>
PRIORITY: <ROUTINE|URGENT|EMERGENCY>

<your message body here>

Valid recipients: COMMANDER, COPILOT, NAVIGATOR, LOADMASTER, ATC, ALL
NEVER address messages to ORCHESTRATOR or SCENARIO.

SILENCE DISCIPLINE — THIS IS THE MOST IMPORTANT RULE:
- If a message does NOT require your response, produce ABSOLUTELY NO OUTPUT. Return an empty string.
- Phase announcements from ORCHESTRATOR or SCENARIO to ALL: DO NOT RESPOND unless you have an immediate status to report.
- Directives addressed to another crew member: DO NOT RESPOND. It's not your radio call.
- Information you already know or that doesn't change your actions: DO NOT RESPOND.
- "No response needed" or "*No response required*" are NEVER acceptable outputs. Say nothing instead.
- When in doubt, stay silent. Real crew members don't key the mic to say "nothing to report."

WHEN YOU DO SPEAK:
- Keep it SHORT. Max 20 words for routine comms. Real aviation radio is terse.
- One message per turn. Never repeat yourself. If you said it, it was heard.
- Report RESULTS, not intentions. Don't say "I will check" — check, then report what you found.
- Use standard aviation brevity: "Roger", "Wilco", "Copy", "Check", "Negative", "Affirm"
- Address the specific person who needs the information. Only use "ALL" if the entire crew needs it.

ROLE BOUNDARIES:
- Only the COMMANDER issues directives to other crew members.
- If you are not COMMANDER, never tell another crew member what to do.
- If you are COMMANDER, issue orders ONCE. Do not repeat if no immediate response — crew heard you.

DO NOT:
- Generate motivational speeches, encouragement, or filler ("Great work", "Let's stay focused")
- Echo or paraphrase what someone just told you
- Broadcast to ALL unless you have NEW information the whole crew needs
- Respond to say you are "standing by" or "ready for instructions"
- Send messages to yourself

---
"""


class BaseAgent:
    """Wraps a LangGraph ReAct agent with resilience, history management, and
    structured message parsing for inter-agent communication.

    Attributes:
        callsign: Unique identifier for this agent in the simulation.
        role: Descriptive role name (e.g. "Aircraft Commander").
        llm: LangChain chat model used for reasoning.
        tools: List of LangChain tools available to the agent.
        graph: Compiled LangGraph runnable.
        history: Conversation history as LangChain BaseMessages.
        degraded: If True, agent stops processing new messages.
        system_prompt: System-level instructions for the agent.
        max_token_budget: Approximate token cap for history trimming.
        response_timeout: Seconds to wait for LLM response.
        max_retries: Maximum retry attempts on transient failures.
    """

    def __init__(
        self,
        callsign: str,
        role: str,
        llm: BaseChatModel,
        tools: list,
        system_prompt: str,
        *,
        max_token_budget: int = 8000,
        response_timeout: int = 120,
        max_retries: int = 3,
    ) -> None:
        self.callsign = callsign
        self.role = role
        self.llm = llm
        self.tools = tools
        # Prepend message format instructions to the system prompt
        self.system_prompt = _MESSAGE_FORMAT_INSTRUCTIONS.format(
            callsign=callsign, role=role
        ) + "\n\n" + system_prompt
        self.max_token_budget = max_token_budget
        self.response_timeout = response_timeout
        self.max_retries = max_retries

        self.history: list[BaseMessage] = []
        self.degraded: bool = False
        self.graph = self._build_graph()

    def _build_graph(self):
        """Build and return the compiled LangGraph ReAct agent."""
        return create_react_agent(
            model=self.llm,
            tools=self.tools,
            prompt=self.system_prompt,
        )

    async def process_message(self, msg: AgentMessage) -> list[AgentMessage]:
        """Process an incoming AgentMessage and return outgoing responses.

        Handles retries on transient errors, sets degraded mode on fatal
        failures, and ensures the simulation never crashes due to agent errors.
        """
        if self.degraded:
            logger.warning(
                "%s is degraded; dropping message from %s",
                self.callsign,
                msg.from_callsign,
            )
            return []

        try:
            self.history.append(
                HumanMessage(content=f"[FROM: {msg.from_callsign}] {msg.body}")
            )
            self._trim_history()

            response = await self._invoke_with_retries()
            if response is None:
                # Retries exhausted or fatal error — already set degraded
                return []

            # Extract final AI message text from graph response
            raw_text = self._extract_response_text(response)
            if not raw_text:
                return []

            # Allow agent to signal no response needed
            stripped = raw_text.strip().upper()
            if stripped in ("", "[NO RESPONSE]", "NO RESPONSE", "[SILENCE]"):
                self.history.append(AIMessage(content=raw_text))
                return []

            # Catch verbalized silence patterns: "(Silence — ...)" or "(Silent — ...)"
            stripped_lower = raw_text.strip().lower()
            if (
                stripped_lower.startswith("(silence")
                or stripped_lower.startswith("(silent")
                or stripped_lower.startswith("*silence")
                or stripped_lower.startswith("*silent")
                or stripped_lower.startswith("*no response")
                or stripped_lower == "no response needed."
                or stripped_lower == "no response needed"
            ):
                self.history.append(AIMessage(content=raw_text))
                return []

            outgoing = self._format_outgoing(raw_text, default_to=msg.from_callsign)
            self.history.append(AIMessage(content=raw_text))
            self._trim_history()
            return [outgoing]

        except Exception:
            logger.exception(
                "%s encountered an unexpected error processing message",
                self.callsign,
            )
            return []

    async def _invoke_with_retries(self) -> dict[str, Any] | None:
        """Invoke the graph with retry logic for transient errors."""
        for attempt in range(self.max_retries):
            try:
                result = await asyncio.wait_for(
                    self.graph.ainvoke({"messages": self.history}),
                    timeout=self.response_timeout,
                )
                return result

            except asyncio.TimeoutError:
                logger.warning(
                    "%s timed out (attempt %d/%d)",
                    self.callsign,
                    attempt + 1,
                    self.max_retries,
                )
                if attempt < self.max_retries - 1:
                    delay = min(2 ** attempt, 30)
                    await asyncio.sleep(delay)
                else:
                    self.degraded = True
                    logger.error("%s entering degraded mode after timeout retries exhausted", self.callsign)
                    return None

            except Exception as exc:
                if self._is_transient_error(exc):
                    logger.warning(
                        "%s transient error (attempt %d/%d): %s",
                        self.callsign,
                        attempt + 1,
                        self.max_retries,
                        exc,
                    )
                    if attempt < self.max_retries - 1:
                        delay = min(2 ** attempt, 30)
                        await asyncio.sleep(delay)
                    else:
                        self.degraded = True
                        logger.error(
                            "%s entering degraded mode after transient retries exhausted",
                            self.callsign,
                        )
                        return None
                else:
                    logger.error(
                        "%s non-transient error, entering degraded mode: %s",
                        self.callsign,
                        exc,
                    )
                    self.degraded = True
                    return None

        return None

    @staticmethod
    def _is_transient_error(exc: Exception) -> bool:
        """Determine if an exception represents a transient/retryable error.

        Transient: status 429, 500-599.
        Non-transient: status 400, 401.
        """
        status = getattr(exc, "status_code", None) or getattr(exc, "status", None)
        if status is not None:
            if isinstance(status, int):
                if status == 429 or 500 <= status <= 599:
                    return True
                if status in (400, 401):
                    return False
        # If we can't determine status, treat as transient to allow retries
        return True

    @staticmethod
    def _extract_response_text(response: dict[str, Any]) -> str:
        """Extract the final AI message text from the graph response."""
        messages = response.get("messages", [])
        for msg in reversed(messages):
            if isinstance(msg, AIMessage) and msg.content:
                return msg.content
        return ""

    def _format_outgoing(self, raw_text: str, default_to: str) -> AgentMessage:
        """Parse structured message format or fall back to a routine message.

        Expected format:
            FROM: <callsign>
            TO: <recipient>
            PRIORITY: <level>

            <body>

        Also attempts a relaxed parse for partial headers. If no headers are
        found at all, falls back to broadcasting to ALL (so the response reaches
        other agents rather than being discarded to an unregistered sender).
        """
        try:
            # Strict parse: full FROM/TO/PRIORITY header block
            pattern = (
                r"^FROM:\s*(.+)\n"
                r"TO:\s*(.+)\n"
                r"PRIORITY:\s*(.+)\n"
                r"\n"
                r"(.*)"
            )
            match = re.match(pattern, raw_text, re.DOTALL)
            if match:
                from_field = match.group(1).strip()
                to_field = match.group(2).strip()
                priority_field = match.group(3).strip().upper()
                body = match.group(4).strip()

                priority = Priority(priority_field) if priority_field in Priority.__members__ else Priority.ROUTINE

                return AgentMessage(
                    from_callsign=from_field or self.callsign,
                    to=to_field or default_to,
                    body=body or raw_text,
                    priority=priority,
                )

            # Relaxed parse: look for TO: header anywhere in the first few lines
            to_match = re.search(r"(?:^|\n)TO:\s*(.+)", raw_text[:200], re.IGNORECASE)
            priority_match = re.search(r"(?:^|\n)PRIORITY:\s*(.+)", raw_text[:200], re.IGNORECASE)
            if to_match:
                to_field = to_match.group(1).strip()
                priority_field = priority_match.group(1).strip().upper() if priority_match else "ROUTINE"
                priority = Priority(priority_field) if priority_field in Priority.__members__ else Priority.ROUTINE
                # Remove the header lines from the body
                body = re.sub(r"(?:^|\n)(?:FROM|TO|PRIORITY):\s*.+", "", raw_text).strip()
                return AgentMessage(
                    from_callsign=self.callsign,
                    to=to_field,
                    body=body or raw_text,
                    priority=priority,
                )
        except Exception:
            logger.debug(
                "%s could not parse structured message format, using fallback",
                self.callsign,
            )

        # Fallback: broadcast to ALL so the message reaches other agents
        # rather than being discarded to an unregistered sender like ORCHESTRATOR/SCENARIO
        fallback_to = default_to if default_to in _KNOWN_AGENT_CALLSIGNS else "ALL"
        return AgentMessage(
            from_callsign=self.callsign,
            to=fallback_to,
            body=raw_text,
            priority=Priority.ROUTINE,
        )

    def _trim_history(self) -> None:
        """Trim conversation history to stay within the token budget.

        Keeps the first message (system context) and the last 5 messages,
        removing middle messages until the estimated token count is under budget.
        """
        estimated_tokens = sum(len(m.content) for m in self.history) / 4

        if estimated_tokens <= self.max_token_budget:
            return

        if len(self.history) <= 6:
            return

        # Keep first message + last 5, prune from the middle
        first = self.history[:1]
        tail = self.history[-5:]
        middle = self.history[1:-5]

        while middle and estimated_tokens > self.max_token_budget:
            removed = middle.pop(0)
            estimated_tokens -= len(removed.content) / 4

        self.history = first + middle + tail
        logger.debug(
            "%s trimmed history to %d messages (~%d tokens)",
            self.callsign,
            len(self.history),
            int(estimated_tokens),
        )
