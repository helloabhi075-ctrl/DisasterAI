
from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    Text,
    ForeignKey,
    Float,
    Boolean
)
from sqlalchemy.sql import func

from database import Base


# USER MODEL
class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String(100), nullable=False)
    email = Column(String(150), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(20), default="user", nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


# DISASTER MODEL
class Disaster(Base):
    __tablename__ = "disasters"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(150), nullable=False)
    disaster_type = Column(String(50), nullable=False)
    description = Column(Text, nullable=False)

    location = Column(String(200), nullable=False)
    latitude = Column(String(30), nullable=True)
    longitude = Column(String(30), nullable=True)

    severity = Column(String(20), default="Medium", nullable=False)
    status = Column(String(30), default="Reported", nullable=False)

    reported_by = Column(Integer, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())


# RESCUE TEAM MODEL
class RescueTeam(Base):
    __tablename__ = "rescue_teams"

    id = Column(Integer, primary_key=True, index=True)

    team_name = Column(String(100), nullable=False)
    team_leader = Column(String(100), nullable=False)
    contact_number = Column(String(20), nullable=False)

    members_count = Column(Integer, default=1, nullable=False)
    location = Column(String(200), nullable=False)

    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)

    status = Column(String(30), default="Available", nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now())


# EMERGENCY RESOURCE MODEL
class EmergencyResource(Base):
    __tablename__ = "emergency_resources"

    id = Column(Integer, primary_key=True, index=True)

    resource_name = Column(String(100), nullable=False)
    category = Column(String(50), nullable=False)

    quantity = Column(Integer, default=0, nullable=False)
    available_quantity = Column(Integer, default=0, nullable=False)

    location = Column(String(200), nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now())


# RESOURCE ALLOCATION MODEL
class ResourceAllocation(Base):
    __tablename__ = "resource_allocations"

    id = Column(Integer, primary_key=True, index=True)

    disaster_id = Column(
        Integer,
        ForeignKey("disasters.id"),
        nullable=False
    )

    team_id = Column(
        Integer,
        ForeignKey("rescue_teams.id"),
        nullable=True
    )

    resource_id = Column(
        Integer,
        ForeignKey("emergency_resources.id"),
        nullable=False
    )

    allocated_quantity = Column(Integer, nullable=False)

    status = Column(String(30), default="Allocated", nullable=False)

    allocated_by = Column(Integer, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())


# EMERGENCY NOTIFICATION MODEL
class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    disaster_id = Column(
        Integer,
        ForeignKey("disasters.id"),
        nullable=True
    )

    title = Column(String(150), nullable=False)
    message = Column(Text, nullable=False)
    severity = Column(String(20), default="High", nullable=False)

    is_read = Column(Boolean, default=False, nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
