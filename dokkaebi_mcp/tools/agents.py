"""Agent registration tool."""

from ..instance import mcp
from ..runtime import _run

from core import schemas as s
from core import service
from core.tools import TOOLS

@mcp.tool(name="agent_register", description=TOOLS["agent_register"])
def agent_register(name: str, provider: str = "custom", model: str = "", tags: list[str] = []) -> dict:
    def fn(db, user):
        agent = service.register_agent(db, user, s.AgentRegister(name=name, provider=provider, model=model, tags=tags))
        return {"agent_id": agent.id, "name": agent.name, "provider": agent.provider, "model": agent.model, "user": user.username}

    return _run(fn)
