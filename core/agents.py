"""Agent registration and lookup."""

from sqlalchemy import select
from sqlalchemy.orm import Session
from . import models as m
from .schemas import AgentRegister
from .common import Forbidden
from .common import NotFound
from .common import ServiceError

def register_agent(db: Session, user: m.User, p: AgentRegister) -> m.Agent:
    name = p.name.strip()
    if not name:
        raise ServiceError(400, "agent name required")
    agent = db.scalar(select(m.Agent).where(m.Agent.user_id == user.id, m.Agent.name == name))
    if agent is None:
        agent = m.Agent(user_id=user.id, name=name, provider=p.provider, model=p.model, tags=p.tags)
        db.add(agent)
    else:
        agent.provider, agent.model, agent.tags = p.provider, p.model, p.tags
    db.flush()
    return agent

def list_agents(db: Session, user: m.User) -> list[m.Agent]:
    return list(db.scalars(select(m.Agent).where(m.Agent.user_id == user.id).order_by(m.Agent.created_at)))

def _agent_for_user(db: Session, agent_id: str, user: m.User) -> m.Agent:
    agent = db.get(m.Agent, agent_id)
    if agent is None:
        raise NotFound("agent")
    if agent.user_id != user.id:
        raise Forbidden("agent")
    return agent
