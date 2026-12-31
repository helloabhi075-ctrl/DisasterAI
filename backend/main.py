
from typing import Optional
import json
import time
import threading
import re
import xml.etree.ElementTree as ET

from datetime import datetime, timezone
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError
from socket import timeout as SocketTimeout

from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import models
from database import Base, engine, get_db
from schemas import UserRegister, UserLogin, UserResponse, TokenResponse
from auth import (
    hash_password,
    verify_password,
    create_access_token,
    get_current_user
)
from agents import run_multi_agent_analysis


# ============================================================
# DATABASE INITIALIZATION
# ============================================================

Base.metadata.create_all(bind=engine)


# ============================================================
# FASTAPI APPLICATION
# ============================================================

app = FastAPI(
    title="DisasterAI API",
    description="AI-Based Disaster Management System",
    version="1.0"
)


# ============================================================
# FRONTEND CONNECTION
# ============================================================

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)


# ============================================================
# INPUT SCHEMAS
# ============================================================

class DisasterLocationUpdate(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class DisasterCreate(BaseModel):
    title: str = Field(min_length=3, max_length=150)
    disaster_type: str = Field(min_length=2, max_length=50)
    description: str = Field(min_length=5)
    location: str = Field(min_length=2, max_length=200)
    latitude: Optional[str] = None
    longitude: Optional[str] = None
    severity: str = "Medium"


class RescueTeamCreate(BaseModel):
    team_name: str = Field(min_length=2, max_length=100)
    team_leader: str = Field(min_length=2, max_length=100)
    contact_number: str = Field(min_length=5, max_length=20)
    members_count: int = Field(ge=1)
    location: str = Field(min_length=2, max_length=200)
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)


class RescueTeamLocationUpdate(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class RescueTeamStatusUpdate(BaseModel):
    status: str


class EmergencyResourceCreate(BaseModel):
    resource_name: str = Field(min_length=2, max_length=100)
    category: str = Field(min_length=2, max_length=50)
    quantity: int = Field(ge=0)
    location: str = Field(min_length=2, max_length=200)


class ResourceAllocationCreate(BaseModel):
    disaster_id: int
    resource_id: int
    allocated_quantity: int = Field(gt=0)
    team_id: Optional[int] = None


# ============================================================
# HELPER FUNCTIONS
# ============================================================

def check_admin(current_user):
    if current_user.role != "admin":
        raise HTTPException(
            status_code=403,
            detail="Only administrators can perform this operation"
        )


def create_emergency_notifications(db, disaster, risk_level):
    users = db.query(models.User).all()

    for user in users:
        notification = models.Notification(
            user_id=user.id,
            disaster_id=disaster.id,
            title=f"{risk_level} Risk Disaster Alert",
            message=(
                f"{disaster.disaster_type} reported at "
                f"{disaster.location}. "
                f"Risk level: {risk_level}."
            ),
            severity=risk_level,
            is_read=False
        )

        db.add(notification)

    db.commit()


# ============================================================
# ROOT AND HEALTH
# ============================================================

@app.get("/")
def home():
    return {
        "message": "Welcome to DisasterAI API",
        "status": "Running"
    }


@app.get("/api/health")
def health():
    return {"status": "healthy"}


# ============================================================
# AUTHENTICATION
# ============================================================

@app.post(
    "/api/auth/register",
    response_model=UserResponse,
    status_code=201
)
def register(
    user_data: UserRegister,
    db: Session = Depends(get_db)
):
    existing_user = db.query(models.User).filter(
        models.User.email == user_data.email
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=400,
            detail="Email is already registered"
        )

    new_user = models.User(
        full_name=user_data.full_name,
        email=user_data.email,
        hashed_password=hash_password(user_data.password),
        role="user"
    )

    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    return new_user


@app.post("/api/auth/login", response_model=TokenResponse)
def login(
    user_data: UserLogin,
    db: Session = Depends(get_db)
):
    user = db.query(models.User).filter(
        models.User.email == user_data.email
    ).first()

    if not user or not verify_password(
        user_data.password,
        user.hashed_password
    ):
        raise HTTPException(
            status_code=401,
            detail="Incorrect email or password"
        )

    token = create_access_token(user.id)

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user
    }


@app.get("/api/auth/me", response_model=UserResponse)
def get_profile(
    current_user=Depends(get_current_user)
):
    return current_user


# ============================================================
# DASHBOARD STATISTICS
# ============================================================

@app.get("/api/dashboard")
def dashboard(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    total = db.query(models.Disaster).count()

    active = db.query(models.Disaster).filter(
        models.Disaster.status != "Resolved"
    ).count()

    high_risk = db.query(models.Disaster).filter(
        models.Disaster.severity == "High",
        models.Disaster.status != "Resolved"
    ).count()

    rescue_teams = db.query(models.RescueTeam).count()

    available_teams = db.query(models.RescueTeam).filter(
        models.RescueTeam.status == "Available"
    ).count()

    available_resources = db.query(
        models.EmergencyResource
    ).with_entities(
        models.EmergencyResource.available_quantity
    ).all()

    total_available_resources = sum(
        item[0] for item in available_resources
    )

    return {
        "total_disasters": total,
        "active_incidents": active,
        "high_risk_areas": high_risk,
        "rescue_teams": rescue_teams,
        "available_teams": available_teams,
        "available_resources": total_available_resources
    }


# ============================================================
# DISASTER MANAGEMENT
# ============================================================

@app.post("/api/disasters", status_code=201)
def create_disaster(
    report: DisasterCreate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    if report.severity not in ["Low", "Medium", "High"]:
        raise HTTPException(
            status_code=400,
            detail="Severity must be Low, Medium, or High"
        )

    disaster = models.Disaster(
        title=report.title,
        disaster_type=report.disaster_type,
        description=report.description,
        location=report.location,
        latitude=report.latitude,
        longitude=report.longitude,
        severity=report.severity,
        status="Reported",
        reported_by=current_user.id
    )

    db.add(disaster)
    db.commit()
    db.refresh(disaster)

    analysis = run_multi_agent_analysis(disaster)

    risk_level = analysis.get(
        "risk_assessment_agent", {}
    ).get("risk_level", "Low")

    if risk_level in ["High", "Critical"]:
        create_emergency_notifications(
            db,
            disaster,
            risk_level
        )

    return {
        "message": "Disaster reported successfully",
        "risk_level": risk_level,
        "disaster": {
            "id": disaster.id,
            "title": disaster.title,
            "disaster_type": disaster.disaster_type,
            "description": disaster.description,
            "location": disaster.location,
            "latitude": disaster.latitude,
            "longitude": disaster.longitude,
            "severity": disaster.severity,
            "status": disaster.status
        }
    }


@app.get("/api/disasters")
def get_disasters(
    db: Session = Depends(get_db)
):
    return db.query(models.Disaster).order_by(
        models.Disaster.created_at.desc()
    ).all()


@app.patch("/api/disasters/{disaster_id}/location")
def update_disaster_location(
    disaster_id: int,
    location_data: DisasterLocationUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    check_admin(current_user)

    disaster = db.query(models.Disaster).filter(
        models.Disaster.id == disaster_id
    ).first()

    if not disaster:
        raise HTTPException(
            status_code=404,
            detail="Disaster not found"
        )

    disaster.latitude = str(location_data.latitude)
    disaster.longitude = str(location_data.longitude)

    db.commit()
    db.refresh(disaster)

    return {
        "message": "Disaster coordinates updated successfully",
        "disaster": disaster
    }


@app.get("/api/disasters/{disaster_id}")
def get_disaster(
    disaster_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    disaster = db.query(models.Disaster).filter(
        models.Disaster.id == disaster_id
    ).first()

    if not disaster:
        raise HTTPException(
            status_code=404,
            detail="Disaster not found"
        )

    return disaster


@app.patch("/api/disasters/{disaster_id}/status")
def update_disaster_status(
    disaster_id: int,
    status: str,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    check_admin(current_user)

    if status not in ["Reported", "Under Review", "Resolved"]:
        raise HTTPException(
            status_code=400,
            detail="Invalid status"
        )

    disaster = db.query(models.Disaster).filter(
        models.Disaster.id == disaster_id
    ).first()

    if not disaster:
        raise HTTPException(
            status_code=404,
            detail="Disaster not found"
        )

    disaster.status = status

    db.commit()
    db.refresh(disaster)

    return {
        "message": "Disaster status updated",
        "status": disaster.status
    }


# ============================================================
# MULTI-AGENT AI ANALYSIS
# ============================================================

@app.get("/api/disasters/{disaster_id}/analysis")
def analyze_disaster(
    disaster_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    disaster = db.query(models.Disaster).filter(
        models.Disaster.id == disaster_id
    ).first()

    if not disaster:
        raise HTTPException(
            status_code=404,
            detail="Disaster not found"
        )

    inventory = db.query(
        models.EmergencyResource
    ).order_by(
        models.EmergencyResource.id.asc()
    ).all()

    inventory_data = [
        {
            "id": item.id,
            "resource_name": item.resource_name,
            "category": item.category,
            "quantity": item.quantity,
            "available_quantity": item.available_quantity,
            "location": item.location
        }
        for item in inventory
    ]

    teams = db.query(
        models.RescueTeam
    ).order_by(
        models.RescueTeam.id.asc()
    ).all()

    team_data = [
        {
            "id": team.id,
            "team_name": team.team_name,
            "team_leader": team.team_leader,
            "members_count": team.members_count,
            "location": team.location,
            "status": team.status
        }
        for team in teams
    ]

    return run_multi_agent_analysis(
        disaster,
        inventory_data,
        team_data
    )


# ============================================================
# RESCUE TEAM MANAGEMENT
# ============================================================

@app.post("/api/rescue-teams", status_code=201)
def create_rescue_team(
    team_data: RescueTeamCreate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    check_admin(current_user)

    team = models.RescueTeam(
        team_name=team_data.team_name,
        team_leader=team_data.team_leader,
        contact_number=team_data.contact_number,
        members_count=team_data.members_count,
        location=team_data.location,
        latitude=team_data.latitude,
        longitude=team_data.longitude,
        status="Available"
    )

    db.add(team)
    db.commit()
    db.refresh(team)

    return {
        "message": "Rescue team added successfully",
        "team": team
    }


@app.get("/api/rescue-teams")
def get_rescue_teams(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    return db.query(models.RescueTeam).order_by(
        models.RescueTeam.id.desc()
    ).all()


@app.patch("/api/rescue-teams/{team_id}/location")
def update_rescue_team_location(
    team_id: int,
    location_data: RescueTeamLocationUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    check_admin(current_user)

    team = db.query(models.RescueTeam).filter(
        models.RescueTeam.id == team_id
    ).first()

    if not team:
        raise HTTPException(
            status_code=404,
            detail="Rescue team not found"
        )

    team.latitude = location_data.latitude
    team.longitude = location_data.longitude

    db.commit()
    db.refresh(team)

    return {
        "message": "Rescue team coordinates updated successfully",
        "team": team
    }


@app.patch("/api/rescue-teams/{team_id}/status")
def update_rescue_team_status(
    team_id: int,
    update_data: RescueTeamStatusUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    check_admin(current_user)

    if update_data.status not in [
        "Available",
        "Deployed",
        "Unavailable"
    ]:
        raise HTTPException(
            status_code=400,
            detail="Invalid team status"
        )

    team = db.query(models.RescueTeam).filter(
        models.RescueTeam.id == team_id
    ).first()

    if not team:
        raise HTTPException(
            status_code=404,
            detail="Rescue team not found"
        )

    team.status = update_data.status

    db.commit()
    db.refresh(team)

    return {
        "message": "Rescue team status updated",
        "team": team
    }


# ============================================================
# EMERGENCY RESOURCE MANAGEMENT
# ============================================================

@app.post("/api/resources", status_code=201)
def create_resource(
    resource_data: EmergencyResourceCreate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    check_admin(current_user)

    resource = models.EmergencyResource(
        resource_name=resource_data.resource_name,
        category=resource_data.category,
        quantity=resource_data.quantity,
        available_quantity=resource_data.quantity,
        location=resource_data.location
    )

    db.add(resource)
    db.commit()
    db.refresh(resource)

    return {
        "message": "Emergency resource added successfully",
        "resource": resource
    }


@app.get("/api/resources")
def get_resources(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    return db.query(models.EmergencyResource).order_by(
        models.EmergencyResource.id.desc()
    ).all()


# ============================================================
# RESOURCE ALLOCATION
# ============================================================

@app.post("/api/allocations", status_code=201)
def allocate_resource(
    allocation_data: ResourceAllocationCreate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    check_admin(current_user)

    disaster = db.query(models.Disaster).filter(
        models.Disaster.id == allocation_data.disaster_id
    ).first()

    if not disaster:
        raise HTTPException(
            status_code=404,
            detail="Disaster not found"
        )

    resource = db.query(models.EmergencyResource).filter(
        models.EmergencyResource.id == allocation_data.resource_id
    ).first()

    if not resource:
        raise HTTPException(
            status_code=404,
            detail="Resource not found"
        )

    if resource.available_quantity < allocation_data.allocated_quantity:
        raise HTTPException(
            status_code=400,
            detail="Not enough resources available"
        )

    team = None

    if allocation_data.team_id is not None:
        team = db.query(models.RescueTeam).filter(
            models.RescueTeam.id == allocation_data.team_id
        ).first()

        if not team:
            raise HTTPException(
                status_code=404,
                detail="Rescue team not found"
            )

        if team.status != "Available":
            raise HTTPException(
                status_code=400,
                detail="Rescue team is not available"
            )

        team.status = "Deployed"

    allocation = models.ResourceAllocation(
        disaster_id=allocation_data.disaster_id,
        resource_id=allocation_data.resource_id,
        team_id=allocation_data.team_id,
        allocated_quantity=allocation_data.allocated_quantity,
        status="Allocated",
        allocated_by=current_user.id
    )

    resource.available_quantity -= allocation_data.allocated_quantity

    db.add(allocation)
    db.commit()
    db.refresh(allocation)

    return {
        "message": "Resource allocated successfully",
        "allocation": allocation,
        "remaining_quantity": resource.available_quantity
    }


@app.get("/api/allocations")
def get_allocations(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    return db.query(models.ResourceAllocation).order_by(
        models.ResourceAllocation.id.desc()
    ).all()


# ============================================================
# EMERGENCY NOTIFICATIONS
# ============================================================

@app.get("/api/notifications")
def get_notifications(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    notifications = db.query(models.Notification).filter(
        models.Notification.user_id == current_user.id
    ).order_by(
        models.Notification.created_at.desc()
    ).all()

    unread_count = db.query(models.Notification).filter(
        models.Notification.user_id == current_user.id,
        models.Notification.is_read == False
    ).count()

    return {
        "notifications": notifications,
        "unread_count": unread_count
    }


@app.patch("/api/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    notification = db.query(models.Notification).filter(
        models.Notification.id == notification_id,
        models.Notification.user_id == current_user.id
    ).first()

    if not notification:
        raise HTTPException(
            status_code=404,
            detail="Notification not found"
        )

    notification.is_read = True

    db.commit()
    db.refresh(notification)

    return {"message": "Notification marked as read"}


@app.patch("/api/notifications/read-all")
def mark_all_notifications_read(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    db.query(models.Notification).filter(
        models.Notification.user_id == current_user.id,
        models.Notification.is_read == False
    ).update(
        {"is_read": True},
        synchronize_session=False
    )

    db.commit()

    return {"message": "All notifications marked as read"}


# ============================================================
# COMMON EXTERNAL JSON/XML/TEXT FEED FETCHER
# ============================================================

def fetch_url_text(url: str, retries=2):
    """Download text from a public feed with bounded retries."""

    delay = 2

    for attempt in range(1, retries + 1):
        try:
            request = Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 DisasterAI/1.0",
                    "Accept": (
                        "application/geo+json, application/json, "
                        "application/atom+xml, application/xml, "
                        "text/xml, text/plain, */*"
                    ),
                    "Accept-Encoding": "identity",
                    "Connection": "close"
                }
            )

            with urlopen(request, timeout=25) as response:
                body = response.read().decode(
                    "utf-8",
                    errors="replace"
                )

                if not body.strip():
                    raise ValueError("Empty feed response")

                return body

        except HTTPError as error:
            if 400 <= error.code < 500 and error.code != 429:
                raise RuntimeError(
                    f"Feed HTTP error: {error.code}"
                ) from error

            error_message = str(error)

        except (
            URLError,
            SocketTimeout,
            TimeoutError,
            ConnectionResetError,
            ConnectionAbortedError,
            OSError,
            ValueError
        ) as error:
            error_message = str(error)

        print(
            f"[DisasterAI] Download attempt {attempt} failed: "
            f"{error_message}"
        )

        if attempt < retries:
            time.sleep(delay)
            delay = min(delay * 2, 8)

    raise RuntimeError("External feed unavailable after retries")


def fetch_json_feed(url: str, retries=3):
    """Fetch and parse a JSON feed."""

    raw_data = fetch_url_text(url, retries=retries)

    try:
        return json.loads(raw_data)
    except json.JSONDecodeError as error:
        raise RuntimeError(
            "External feed returned invalid JSON"
        ) from error


# ============================================================
# AUTOMATIC DISASTER MONITORING CACHE
# ============================================================

AUTOMATIC_DATA_LOCK = threading.Lock()

AUTOMATIC_DATA = {
    "earthquakes": [],
    "volcanoes": [],
    "tsunamis": [],
    "floods": [],
    "source_status": {
        "USGS": "Starting background monitor",
        "NASA_EONET": "Starting background monitor",
        "NOAA_PTWC": "Starting background monitor",
        "NOAA_NTWC": "Starting background monitor",
        "INCOIS": (
            "Official Indian tsunami portal available; "
            "a verified public machine-readable feed URL is required"
        )
    },
    "fetched_at": None,
    "monitoring_coverage": (
        "Worldwide USGS earthquakes; NASA EONET volcano events; "
        "NOAA PTWC and NTWC tsunami bulletins. "
        "INCOIS portal is listed for official Indian Ocean verification."
    ),
    "disclaimer": (
        "External feeds provide situational awareness, not guaranteed "
        "life-safety alerts. EONET is curated event metadata and may not "
        "include every eruption. Tsunami bulletins must be verified with "
        "the responsible official warning center. Never use this project "
        "as a replacement for government emergency instructions."
    ),
    "total_events": 0,
    "total_volcanoes": 0,
    "total_tsunamis": 0
}

MONITOR_RETRY_SECONDS = 30
EARTHQUAKE_REFRESH_SECONDS = 300
VOLCANO_REFRESH_SECONDS = 900
TSUNAMI_REFRESH_SECONDS = 120


def update_automatic_cache(source, events=None, status=None):
    """Safely update one event category and its source status."""

    with AUTOMATIC_DATA_LOCK:

        if events is not None:
            if source == "USGS":
                AUTOMATIC_DATA["earthquakes"] = events

            elif source == "NASA_EONET":
                AUTOMATIC_DATA["volcanoes"] = events

            elif source in ["NOAA_PTWC", "NOAA_NTWC"]:
                existing = [
                    item for item in AUTOMATIC_DATA["tsunamis"]
                    if item.get("source") != source
                ]

                AUTOMATIC_DATA["tsunamis"] = existing + events

        if status is not None:
            AUTOMATIC_DATA["source_status"][source] = status

        AUTOMATIC_DATA["total_volcanoes"] = len(
            AUTOMATIC_DATA["volcanoes"]
        )

        AUTOMATIC_DATA["total_tsunamis"] = len(
            AUTOMATIC_DATA["tsunamis"]
        )

        AUTOMATIC_DATA["total_events"] = (
            len(AUTOMATIC_DATA["earthquakes"]) +
            len(AUTOMATIC_DATA["volcanoes"]) +
            len(AUTOMATIC_DATA["tsunamis"])
        )

        AUTOMATIC_DATA["fetched_at"] = datetime.now(
            timezone.utc
        ).isoformat()


# ============================================================
# AUTOMATIC EARTHQUAKE MONITORING
# WORLDWIDE USGS FEED
# ============================================================

def fetch_usgs_earthquakes():
    """Fetch worldwide magnitude 2.5+ earthquakes from USGS."""

    url = (
        "https://earthquake.usgs.gov/earthquakes/feed/v1.0/"
        "summary/2.5_day.geojson"
    )

    payload = fetch_json_feed(url, retries=2)
    events = []

    for feature in payload.get("features", []):

        properties = feature.get("properties") or {}
        geometry = feature.get("geometry") or {}
        coordinates = geometry.get("coordinates") or []

        if len(coordinates) < 2:
            continue

        try:
            longitude = float(coordinates[0])
            latitude = float(coordinates[1])
            magnitude = float(properties.get("mag") or 0)
        except (TypeError, ValueError):
            continue

        timestamp_ms = properties.get("time")
        event_time = None

        if timestamp_ms is not None:
            event_time = datetime.fromtimestamp(
                timestamp_ms / 1000,
                tz=timezone.utc
            ).isoformat()

        if magnitude >= 5.0:
            severity = "High"
        elif magnitude >= 4.0:
            severity = "Medium"
        else:
            severity = "Low"

        events.append({
            "id": f"usgs-{feature.get('id', '')}",
            "source": "USGS",
            "source_type": "earthquake_observation",
            "title": properties.get("title") or "Earthquake detected",
            "disaster_type": "Earthquake",
            "description": (
                f"USGS-reported earthquake with magnitude "
                f"{magnitude:.1f}. Magnitude is not a local damage estimate."
            ),
            "location": properties.get("place") or "Unknown location",
            "latitude": latitude,
            "longitude": longitude,
            "magnitude": magnitude,
            "severity": severity,
            "event_time": event_time,
            "source_url": properties.get("url"),
            "status": "External event - review"
        })

    return events


# ============================================================
# AUTOMATIC VOLCANO MONITORING
# NASA EONET API
# ============================================================

def extract_eonet_point(geometry):
    """Extract a map point from NASA EONET GeoJSON geometry."""

    if not isinstance(geometry, dict):
        return None, None

    if isinstance(geometry.get("geometry"), dict):
        geometry = geometry["geometry"]

    geometry_type = geometry.get("type")
    coordinates = geometry.get("coordinates")

    if not coordinates:
        return None, None

    try:
        if geometry_type == "Point":
            longitude = float(coordinates[0])
            latitude = float(coordinates[1])

            if -90 <= latitude <= 90 and -180 <= longitude <= 180:
                return latitude, longitude

            return None, None

        points = []

        def collect_points(value):
            if (
                isinstance(value, (list, tuple))
                and len(value) >= 2
                and isinstance(value[0], (int, float))
                and isinstance(value[1], (int, float))
            ):
                longitude = float(value[0])
                latitude = float(value[1])

                if (
                    -90 <= latitude <= 90
                    and -180 <= longitude <= 180
                ):
                    points.append((latitude, longitude))

            elif isinstance(value, (list, tuple)):
                for child in value:
                    collect_points(child)

        collect_points(coordinates)

        if not points:
            return None, None

        latitude = sum(point[0] for point in points) / len(points)
        longitude = sum(point[1] for point in points) / len(points)

        if -90 <= latitude <= 90 and -180 <= longitude <= 180:
            return latitude, longitude

        return None, None

    except (TypeError, ValueError, IndexError):
        return None, None


def fetch_nasa_volcanoes():
    """Fetch open volcano events from NASA EONET."""

    url = (
        "https://eonet.gsfc.nasa.gov/api/v3/events"
        "?category=volcanoes&status=open&limit=100&days=365"
    )

    payload = fetch_json_feed(url, retries=2)
    events = []

    for event in payload.get("events", []):

        geometries = event.get("geometry") or []

        latitude = None
        longitude = None
        event_date = None

        for geometry_item in reversed(geometries):

            latitude, longitude = extract_eonet_point(
                geometry_item
            )

            if latitude is not None and longitude is not None:
                event_date = geometry_item.get("date")
                break

        if event_date is None and geometries:
            event_date = geometries[-1].get("date")

        sources = event.get("sources") or []

        source_links = [
            item.get("url")
            for item in sources
            if item.get("url")
        ]

        title = event.get("title") or "Volcanic activity event"

        description = event.get("description") or (
            "NASA EONET curated volcano event. "
            "Check the source link for details."
        )

        events.append({
            "id": f"eonet-volcano-{event.get('id', '')}",
            "source": "NASA_EONET",
            "source_type": "curated_volcano_event",
            "title": title,
            "disaster_type": "Volcanic Eruption",
            "description": description,
            "location": title,
            "latitude": latitude,
            "longitude": longitude,
            "severity": "Unclassified",
            "event_time": event_date,
            "source_url": event.get("link"),
            "related_sources": source_links,
            "status": (
                "Open EONET event - verify current activity "
                "with the responsible volcano observatory"
            )
        })

    return events


# ============================================================
# TSUNAMI MONITORING
# NOAA OFFICIAL ATOM + CAP + TEXT BULLETINS
# ============================================================

NOAA_TSUNAMI_FEEDS = {
    "NOAA_PTWC": (
        "https://www.tsunami.gov/events/xml/PHEBAtom.xml"
    ),
    "NOAA_NTWC": (
        "https://www.tsunami.gov/events/xml/PAAQAtom.xml"
    )
}


def valid_coordinates(latitude, longitude):
    """Validate geographic coordinates."""

    try:
        latitude = float(latitude)
        longitude = float(longitude)

        if (
            -90 <= latitude <= 90
            and -180 <= longitude <= 180
        ):
            return latitude, longitude

    except (TypeError, ValueError):
        pass

    return None, None


def atom_text(element, tag_names):
    """Read text from an Atom/RSS element using local tag names."""

    if element is None:
        return ""

    wanted = set(tag_names)

    for child in element.iter():
        local_name = child.tag.split("}")[-1]

        if local_name in wanted and child.text:
            return child.text.strip()

    return ""


def atom_link(element):
    """Find a usable Atom/RSS link."""

    if element is None:
        return None

    for child in element.iter():
        if child.tag.split("}")[-1] == "link":
            href = child.attrib.get("href")
            rel = child.attrib.get("rel", "alternate")

            if href and rel == "alternate":
                return href

    for child in element.iter():
        if child.tag.split("}")[-1] == "link":
            href = child.attrib.get("href")

            if href:
                return href

            if child.text:
                return child.text.strip()

    return None


def classify_tsunami_bulletin(text):
    """Classify bulletin wording without inventing an alert."""

    upper_text = text.upper()

    if "WARNING" in upper_text:
        return "Warning"

    if "WATCH" in upper_text:
        return "Watch"

    if "ADVISORY" in upper_text:
        return "Advisory"

    if "INFORMATION" in upper_text or "NO THREAT" in upper_text:
        return "Information"

    return "Bulletin"


def extract_tsunami_coordinates(text):
    """
    Extract coordinates explicitly written in NOAA bulletin text.

    Supports:
      51.5 North 179.9 West
      16.4 NORTH 93.8 WEST
      12.5N 88.4E
      12.5 N, 88.4 E
      12.5S 88.4W
      LATITUDE: 12.5 LONGITUDE: 88.4
      LAT=12.5 LON=88.4
      COORDINATES: 12.5, 88.4
    """

    if not text:
        return None, None

    # --------------------------------------------------------
    # FORMAT 1: 51.5 North 179.9 West
    # Supports full direction names and abbreviations.
    # --------------------------------------------------------

    directional_pattern = re.compile(
        r"(?<![\d.])"
        r"(-?\d{1,2}(?:\.\d+)?)\s*"
        r"(NORTH|SOUTH|N|S)"
        r"[\s,;/]+"
        r"(-?\d{1,3}(?:\.\d+)?)\s*"
        r"(EAST|WEST|E|W)"
        r"(?![A-Z])",
        re.IGNORECASE
    )

    match = directional_pattern.search(text)

    if match:
        latitude = abs(float(match.group(1)))
        longitude = abs(float(match.group(3)))

        lat_direction = match.group(2).upper()
        lon_direction = match.group(4).upper()

        if lat_direction in ["S", "SOUTH"]:
            latitude = -latitude

        if lon_direction in ["W", "WEST"]:
            longitude = -longitude

        return valid_coordinates(latitude, longitude)

    # --------------------------------------------------------
    # FORMAT 2: LATITUDE 12.5 LONGITUDE 88.4
    # --------------------------------------------------------

    named_pattern = re.compile(
        r"(?:LATITUDE|LAT)\s*[:=]?\s*"
        r"(-?\d{1,2}(?:\.\d+)?)\s*"
        r"(NORTH|SOUTH|N|S)?"
        r".{0,100}?"
        r"(?:LONGITUDE|LON|LNG)\s*[:=]?\s*"
        r"(-?\d{1,3}(?:\.\d+)?)\s*"
        r"(EAST|WEST|E|W)?",
        re.IGNORECASE | re.DOTALL
    )

    match = named_pattern.search(text)

    if match:
        latitude = float(match.group(1))
        longitude = float(match.group(3))

        lat_direction = (match.group(2) or "").upper()
        lon_direction = (match.group(4) or "").upper()

        if lat_direction:
            latitude = abs(latitude)

            if lat_direction in ["S", "SOUTH"]:
                latitude = -latitude

        if lon_direction:
            longitude = abs(longitude)

            if lon_direction in ["W", "WEST"]:
                longitude = -longitude

        return valid_coordinates(latitude, longitude)

    # --------------------------------------------------------
    # FORMAT 3: COORDINATES: 12.5, 88.4
    # --------------------------------------------------------

    labelled_pair_pattern = re.compile(
        r"(?:COORDINATES|EPICENTER|EPICENTRE)"
        r"\s*[:=]\s*"
        r"(-?\d{1,2}(?:\.\d+)?)"
        r"\s*[,/ ]+\s*"
        r"(-?\d{1,3}(?:\.\d+)?)",
        re.IGNORECASE
    )

    match = labelled_pair_pattern.search(text)

    if match:
        return valid_coordinates(
            match.group(1),
            match.group(2)
        )

    return None, None


def extract_cap_coordinates(xml_text):
    """
    Extract warning-area coordinates from NOAA CAP XML.

    CAP circle:
      latitude,longitude,radius

    CAP polygon:
      latitude,longitude latitude,longitude ...

    Polygon markers use the average of source-provided vertices.
    This represents the warning area, not the tsunami source point.
    """

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None, None, None

    area_names = []
    coordinate_candidates = []

    for area in root.iter():

        if area.tag.split("}")[-1] != "area":
            continue

        area_description = ""

        for child in area:
            if child.tag.split("}")[-1] == "areaDesc":
                area_description = (
                    child.text.strip()
                    if child.text else ""
                )
                break

        if area_description and area_description not in area_names:
            area_names.append(area_description)

        for child in area:

            if child.tag.split("}")[-1] != "circle":
                continue

            if not child.text:
                continue

            values = child.text.strip().split(",")

            if len(values) < 2:
                continue

            coordinates = valid_coordinates(
                values[0],
                values[1]
            )

            if coordinates[0] is not None:
                coordinate_candidates.append(coordinates)

        for child in area:

            if child.tag.split("}")[-1] != "polygon":
                continue

            if not child.text:
                continue

            points = []

            for pair in child.text.strip().split():
                values = pair.split(",")

                if len(values) < 2:
                    continue

                coordinates = valid_coordinates(
                    values[0],
                    values[1]
                )

                if coordinates[0] is not None:
                    points.append(coordinates)

            if points:
                average_latitude = (
                    sum(point[0] for point in points)
                    / len(points)
                )

                average_longitude = (
                    sum(point[1] for point in points)
                    / len(points)
                )

                coordinate_candidates.append(
                    (average_latitude, average_longitude)
                )

    if coordinate_candidates:
        latitude, longitude = coordinate_candidates[0]
    else:
        latitude, longitude = None, None

    location = "; ".join(area_names) if area_names else None

    return latitude, longitude, location


def extract_cap_details(xml_text):
    """Extract useful CAP fields and area coordinates."""

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None, None, None, {}

    latitude, longitude, location = extract_cap_coordinates(
        xml_text
    )

    cap_details = {}

    wanted_fields = {
        "event",
        "headline",
        "description",
        "instruction",
        "severity",
        "certainty",
        "urgency"
    }

    for child in root.iter():

        local_name = child.tag.split("}")[-1]

        if local_name in wanted_fields and child.text:
            value = child.text.strip()

            if value:
                cap_details[local_name] = value

    return latitude, longitude, location, cap_details


def fetch_noaa_bulletin_details(link):
    """
    Fetch the actual NOAA bulletin.

    Supports:
      - CAP XML bulletins
      - Plain-text NOAA bulletins

    Only HTTPS links hosted on tsunami.gov are accepted.
    No coordinates are guessed from place names.
    """

    if not link:
        return None, None, None, {}

    try:
        parsed_url = urlparse(link)

        if parsed_url.scheme != "https":
            return None, None, None, {}

        if parsed_url.hostname not in [
            "www.tsunami.gov",
            "tsunami.gov"
        ]:
            return None, None, None, {}

        bulletin_text = fetch_url_text(
            link,
            retries=1
        )

        # First try CAP XML.
        latitude, longitude, location, cap_details = (
            extract_cap_details(bulletin_text)
        )

        if latitude is not None and longitude is not None:
            return latitude, longitude, location, cap_details

        # Then try explicit coordinates in plain text.
        text_latitude, text_longitude = (
            extract_tsunami_coordinates(bulletin_text)
        )

        if (
            text_latitude is not None
            and text_longitude is not None
        ):
            latitude = text_latitude
            longitude = text_longitude

        if not location:
            location = None

        if not cap_details:
            cap_details = {}

        cap_details["bulletin_format"] = (
            "CAP/XML or plain text"
        )

        return latitude, longitude, location, cap_details

    except Exception as error:
        print(
            f"[NOAA Bulletin] Could not read bulletin: {error}"
        )

        return None, None, None, {}


def parse_noaa_tsunami_feed(xml_text, source):
    """Parse NOAA Atom feed and inspect linked official bulletins."""

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as error:
        raise RuntimeError(
            f"{source} returned invalid XML"
        ) from error

    entries = []

    for element in root.iter():

        if element.tag.split("}")[-1] not in ["entry", "item"]:
            continue

        title = atom_text(element, ["title"])

        summary = atom_text(
            element,
            ["summary", "content", "description"]
        )

        published = atom_text(
            element,
            ["updated", "published", "pubDate"]
        )

        identifier = atom_text(element, ["id", "guid"])
        link = atom_link(element)

        combined_text = f"{title} {summary}".strip()

        if not combined_text:
            continue

        severity = classify_tsunami_bulletin(combined_text)

        # First try coordinates in Atom title and summary.
        latitude, longitude = extract_tsunami_coordinates(
            combined_text
        )

        location = "See official bulletin"
        cap_details = {}

        # Then inspect the linked NOAA bulletin itself.
        if link:

            (
                bulletin_latitude,
                bulletin_longitude,
                bulletin_location,
                cap_details
            ) = fetch_noaa_bulletin_details(link)

            if (
                bulletin_latitude is not None
                and bulletin_longitude is not None
            ):
                latitude = bulletin_latitude
                longitude = bulletin_longitude

            if bulletin_location:
                location = bulletin_location

        description = (
            cap_details.get("description")
            or summary
            or title
        )

        final_title = (
            cap_details.get("headline")
            or title
            or "Tsunami bulletin"
        )

        entries.append({
            "id": (
                f"{source.lower()}-{identifier}"
                if identifier else
                f"{source.lower()}-{len(entries) + 1}"
            ),
            "source": source,
            "source_type": "official_tsunami_bulletin",
            "title": final_title,
            "disaster_type": "Tsunami Bulletin",
            "description": description,
            "location": location,
            "latitude": latitude,
            "longitude": longitude,
            "severity": severity,
            "event_time": published or None,
            "source_url": link,
            "cap_details": cap_details,
            "status": (
                "Official warning-center bulletin. "
                "Read the full bulletin for affected areas "
                "and emergency instructions."
            )
        })

    return entries


def fetch_noaa_tsunami_bulletins(source, url):
    xml_text = fetch_url_text(url, retries=2)

    return parse_noaa_tsunami_feed(
        xml_text,
        source
    )


# ============================================================
# BACKGROUND MONITOR WORKERS
# ============================================================

def run_monitor(source, fetch_function, refresh_seconds):
    """Run a monitor continuously with automatic retry."""

    while True:
        try:
            print(f"[{source}] Checking external event feed...")

            events = fetch_function()

            update_automatic_cache(
                source,
                events=events,
                status=(
                    f"Available - {len(events)} records; "
                    f"next refresh in {refresh_seconds} seconds"
                )
            )

            print(
                f"[{source}] Updated successfully: {len(events)} records"
            )

            time.sleep(refresh_seconds)

        except Exception as error:
            update_automatic_cache(
                source,
                status=(
                    "Unavailable - retrying: "
                    f"{str(error)[:140]}"
                )
            )

            print(
                f"[{source}] Feed unavailable: {error}. "
                f"Retrying in {MONITOR_RETRY_SECONDS} seconds..."
            )

            time.sleep(MONITOR_RETRY_SECONDS)


def usgs_worker():
    run_monitor(
        "USGS",
        fetch_usgs_earthquakes,
        EARTHQUAKE_REFRESH_SECONDS
    )


def nasa_volcano_worker():
    run_monitor(
        "NASA_EONET",
        fetch_nasa_volcanoes,
        VOLCANO_REFRESH_SECONDS
    )


def noaa_ptwc_worker():
    run_monitor(
        "NOAA_PTWC",
        lambda: fetch_noaa_tsunami_bulletins(
            "NOAA_PTWC",
            NOAA_TSUNAMI_FEEDS["NOAA_PTWC"]
        ),
        TSUNAMI_REFRESH_SECONDS
    )


def noaa_ntwc_worker():
    run_monitor(
        "NOAA_NTWC",
        lambda: fetch_noaa_tsunami_bulletins(
            "NOAA_NTWC",
            NOAA_TSUNAMI_FEEDS["NOAA_NTWC"]
        ),
        TSUNAMI_REFRESH_SECONDS
    )


# ============================================================
# INCOIS OFFICIAL INDIA TSUNAMI STATUS
# ============================================================

def set_incois_status():
    """Set the status of the official Indian tsunami portal."""

    with AUTOMATIC_DATA_LOCK:
        AUTOMATIC_DATA["source_status"]["INCOIS"] = (
            "Portal available for official verification; "
            "automated feed not connected"
        )


# ============================================================
# START BACKGROUND MONITORS
# ============================================================

@app.on_event("startup")
def start_background_monitors():
    """Start independent event monitors without blocking API startup."""

    set_incois_status()

    workers = [
        ("DisasterAI-USGS-Monitor", usgs_worker),
        ("DisasterAI-NASA-Volcano-Monitor", nasa_volcano_worker),
        ("DisasterAI-NOAA-PTWC-Monitor", noaa_ptwc_worker),
        ("DisasterAI-NOAA-NTWC-Monitor", noaa_ntwc_worker)
    ]

    for name, target in workers:

        thread = threading.Thread(
            target=target,
            name=name,
            daemon=True
        )

        thread.start()

        print(f"[DisasterAI] Started background monitor: {name}")


# ============================================================
# NEARBY HOSPITALS AND CANDIDATE SHELTERS
# PUBLIC ENDPOINT - LOGIN NOT REQUIRED
# Uses backend requests to avoid browser CORS issues.
# ============================================================

from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as FuturesTimeoutError
from urllib.parse import urlencode

NEARBY_PLACES_CACHE = {}
NEARBY_PLACES_CACHE_LOCK = threading.Lock()
NEARBY_PLACES_CACHE_TTL = 600
NEARBY_PLACES_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter"
]


def _overpass_nearby_request(endpoint, query):
    """Request nearby places from one Overpass mirror."""
    request = Request(
        endpoint,
        data=urlencode({"data": query}).encode("utf-8"),
        headers={
            "User-Agent": "DisasterAI/1.0 (evacuation-planning-demo)",
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded"
        },
        method="POST"
    )

    with urlopen(request, timeout=9) as response:
        payload = response.read().decode("utf-8", errors="replace")

    parsed = json.loads(payload)
    if not isinstance(parsed, dict) or not isinstance(parsed.get("elements"), list):
        raise RuntimeError("Overpass returned an unexpected response")
    return parsed


@app.get("/api/nearby-places")
def get_nearby_places(
    latitude: float,
    longitude: float,
    radius: int = 5000
):
    """Find nearby hospitals and candidate shelter/assembly locations."""
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise HTTPException(status_code=400, detail="Invalid coordinates")

    radius = max(1000, min(int(radius), 15000))
    cache_key = (round(latitude, 3), round(longitude, 3), radius)
    now = time.time()

    with NEARBY_PLACES_CACHE_LOCK:
        cached = NEARBY_PLACES_CACHE.get(cache_key)
        if cached and now - cached["timestamp"] < NEARBY_PLACES_CACHE_TTL:
            return {
                "places": cached["places"],
                "count": len(cached["places"]),
                "radius_m": radius,
                "source": "OpenStreetMap (cached)",
                "cached": True
            }

    query = f"""
    [out:json][timeout:8];
    (
      nwr(around:{radius},{latitude},{longitude})[\"amenity\"~\"^(hospital|shelter|community_centre)$\"];
      nwr(around:{radius},{latitude},{longitude})[\"healthcare\"=\"hospital\"];
      nwr(around:{radius},{latitude},{longitude})[\"emergency\"=\"assembly_point\"];
    );
    out center tags;
    """

    errors = []
    payload = None

    # Query mirrors concurrently and accept the first valid response.
    with ThreadPoolExecutor(max_workers=len(NEARBY_PLACES_ENDPOINTS)) as executor:
        futures = {
            executor.submit(_overpass_nearby_request, endpoint, query): endpoint
            for endpoint in NEARBY_PLACES_ENDPOINTS
        }

        try:
            for future in as_completed(futures, timeout=11):
                endpoint = futures[future]
                try:
                    payload = future.result()
                    break
                except Exception as error:
                    errors.append(f"{endpoint}: {str(error)[:100]}")
        except FuturesTimeoutError:
            pass

        for future in futures:
            if not future.done():
                future.cancel()

    if payload is None:
        raise HTTPException(
            status_code=503,
            detail="Nearby-place services are temporarily busy. Please try again shortly."
        )

    places = []
    for element in payload.get("elements", []):
        tags = element.get("tags") or {}
        point = element.get("center") or element
        try:
            place_lat = float(point.get("lat"))
            place_lon = float(point.get("lon"))
        except (TypeError, ValueError):
            continue

        is_hospital = (
            tags.get("amenity") == "hospital"
            or tags.get("healthcare") == "hospital"
        )
        place_type = "Hospital" if is_hospital else "Candidate shelter / assembly place"
        name = tags.get("name") or tags.get("operator") or (
            "Unnamed hospital" if is_hospital else "Unnamed possible shelter"
        )
        address = ", ".join(filter(None, [
            tags.get("addr:street"),
            tags.get("addr:city") or tags.get("addr:suburb")
        ]))

        places.append({
            "id": f"{element.get('type', 'place')}-{element.get('id', '')}",
            "name": name,
            "type": place_type,
            "latitude": place_lat,
            "longitude": place_lon,
            "address": address,
            "source": "OpenStreetMap",
            "tags": tags
        })

    # De-duplicate and sort by straight-line distance from the selected point.
    unique = {place["id"]: place for place in places}
    places = list(unique.values())

    def distance_km(place):
        from math import radians, sin, cos, atan2, sqrt
        d_lat = radians(place["latitude"] - latitude)
        d_lon = radians(place["longitude"] - longitude)
        a = sin(d_lat / 2) ** 2 + cos(radians(latitude)) * cos(radians(place["latitude"])) * sin(d_lon / 2) ** 2
        return 6371 * 2 * atan2(sqrt(a), sqrt(1 - a))

    places.sort(key=distance_km)

    with NEARBY_PLACES_CACHE_LOCK:
        NEARBY_PLACES_CACHE[cache_key] = {
            "timestamp": time.time(),
            "places": places
        }

    return {
        "places": places,
        "count": len(places),
        "radius_m": radius,
        "source": "OpenStreetMap",
        "cached": False
    }


# ============================================================
# AUTOMATIC DISASTERS API
# PUBLIC ENDPOINT - LOGIN NOT REQUIRED
# ============================================================

@app.get("/api/automatic-disasters")
def get_automatic_disasters():
    """Return cached earthquake, volcano and tsunami information."""

    with AUTOMATIC_DATA_LOCK:

        results = {
            "earthquakes": list(
                AUTOMATIC_DATA["earthquakes"]
            ),
            "volcanoes": list(
                AUTOMATIC_DATA["volcanoes"]
            ),
            "tsunamis": list(
                AUTOMATIC_DATA["tsunamis"]
            ),
            "floods": [],
            "source_status": dict(
                AUTOMATIC_DATA["source_status"]
            ),
            "fetched_at": AUTOMATIC_DATA["fetched_at"],
            "monitoring_coverage": AUTOMATIC_DATA[
                "monitoring_coverage"
            ],
            "disclaimer": AUTOMATIC_DATA["disclaimer"],
            "total_events": AUTOMATIC_DATA["total_events"],
            "total_volcanoes": AUTOMATIC_DATA["total_volcanoes"],
            "total_tsunamis": AUTOMATIC_DATA["total_tsunamis"]
        }

    return results


@app.get("/api/monitoring-sources")
def get_monitoring_sources():
    """Return source descriptions and official verification links."""

    with AUTOMATIC_DATA_LOCK:
        statuses = dict(AUTOMATIC_DATA["source_status"])

    return {
        "sources": [
            {
                "name": "USGS Earthquake Hazards Program",
                "type": "Earthquake observations",
                "url": (
                    "https://earthquake.usgs.gov/earthquakes/feed/"
                    "v1.0/summary/2.5_day.geojson"
                ),
                "status": statuses.get("USGS")
            },
            {
                "name": "NASA EONET",
                "type": "Curated volcano event metadata",
                "url": "https://eonet.gsfc.nasa.gov/",
                "status": statuses.get("NASA_EONET")
            },
            {
                "name": "NOAA Pacific Tsunami Warning Center",
                "type": "Tsunami bulletins",
                "url": "https://www.tsunami.gov/",
                "status": statuses.get("NOAA_PTWC")
            },
            {
                "name": "NOAA National Tsunami Warning Center",
                "type": "Tsunami bulletins",
                "url": "https://www.tsunami.gov/",
                "status": statuses.get("NOAA_NTWC")
            },
            {
                "name": "INCOIS - Indian Tsunami Early Warning System",
                "type": "Official Indian Ocean tsunami information",
                "url": "https://tsunami.incois.gov.in/TEWS/",
                "status": statuses.get("INCOIS")
            }
        ],
        "note": (
            "Source availability depends on external network access. "
            "INCOIS is listed as an official verification portal; "
            "its automated feed is not connected in this version."
        )
    }
