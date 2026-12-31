
# ============================================================
# DISASTERAI - MULTI-AGENT DISASTER MANAGEMENT ENGINE
# Five-agent coordination using database inventory and teams
# ============================================================


# ------------------------------------------------------------
# HELPER FUNCTIONS
# ------------------------------------------------------------

def safe_text(value, default="Unknown"):
    if value is None or str(value).strip() == "":
        return default
    return str(value).strip()


def normalize(value):
    """
    Normalize text for reliable comparison.
    Handles capitalization, hyphens, underscores and extra spaces.
    """
    import re

    text = safe_text(value, "").lower()
    text = text.replace("-", " ").replace("_", " ")
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return " ".join(text.split())


def safe_int(value, default=0):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return default


def location_match_score(disaster_location, item_location):
    """
    Returns a location relevance score.

    3 = exact location
    2 = same city / location
    1 = partial location match
    0 = different or unknown location
    """

    disaster_loc = normalize(disaster_location)
    item_loc = normalize(item_location)

    if not disaster_loc or not item_loc:
        return 0

    if disaster_loc == item_loc:
        return 3

    disaster_city = disaster_loc.split(",")[0].strip()
    item_city = item_loc.split(",")[0].strip()

    if disaster_city and item_city and disaster_city == item_city:
        return 2

    if (
        disaster_city
        and item_city
        and (
            disaster_city in item_loc
            or item_city in disaster_loc
        )
    ):
        return 1

    return 0


# ------------------------------------------------------------
# RESOURCE MATCHING CONFIGURATION
# ------------------------------------------------------------

# These aliases prevent unrelated resources from matching merely
# because they share one common word.

RESOURCE_ALIASES = {

    "rescue boats": [
        "rescue boat",
        "rescue boats",
        "boat",
        "boats",
        "watercraft"
    ],

    "life jackets": [
        "life jacket",
        "life jackets",
        "life vest",
        "life vests",
        "personal flotation device",
        "pfd"
    ],

    "medical kits": [
        "medical kit",
        "medical kits",
        "first aid kit",
        "first aid kits",
        "medical supplies",
        "first aid supplies"
    ],

    "food and drinking water": [
        "drinking water",
        "bottled water",
        "water supply",
        "food supplies",
        "food and water",
        "emergency food",
        "food"
    ],

    "emergency communication equipment": [
        "communication equipment",
        "communication device",
        "communication devices",
        "emergency radio",
        "radio equipment",
        "walkie talkie",
        "walkie talkies",
        "satellite phone",
        "satellite phones"
    ],

    "fire engines": [
        "fire engine",
        "fire engines",
        "fire truck",
        "fire trucks"
    ],

    "fire extinguishers": [
        "fire extinguisher",
        "fire extinguishers"
    ],

    "water tankers": [
        "water tanker",
        "water tankers"
    ],

    "search and rescue teams": [
        "search and rescue equipment",
        "search equipment",
        "rescue equipment"
    ],

    "ambulances": [
        "ambulance",
        "ambulances"
    ],

    "heavy equipment": [
        "excavator",
        "excavators",
        "heavy machinery",
        "heavy equipment"
    ],

    "temporary shelters": [
        "temporary shelter",
        "temporary shelters",
        "shelter",
        "shelters",
        "tents",
        "emergency tents"
    ],

    "emergency shelters": [
        "emergency shelter",
        "emergency shelters",
        "temporary shelter",
        "temporary shelters",
        "shelters",
        "tents"
    ],

    "protective masks": [
        "protective mask",
        "protective masks",
        "respirator",
        "respirators",
        "n95 mask",
        "n95 masks"
    ]
}


# These recommendations are managed through the rescue team
# database, not through the emergency inventory table.

TEAM_RECOMMENDATIONS = {
    "rescue teams",
    "search and rescue teams"
}


def phrase_matches(text, phrases):
    """
    Match complete normalized phrases rather than individual words.
    """

    normalized_text = normalize(text)

    if not normalized_text:
        return False

    for phrase in phrases:
        normalized_phrase = normalize(phrase)

        if normalized_phrase and normalized_phrase in normalized_text:
            return True

    return False


def match_inventory_item(recommendation, item):
    """
    Checks whether an inventory item genuinely matches
    a recommended resource.
    """

    recommendation_key = normalize(recommendation)

    if recommendation_key in TEAM_RECOMMENDATIONS:
        return False

    aliases = RESOURCE_ALIASES.get(
        recommendation_key,
        [recommendation]
    )

    resource_name = normalize(item.get("resource_name"))
    category = normalize(item.get("category"))

    # Match resource name using specific aliases.
    if phrase_matches(resource_name, aliases):
        return True

    # Category matching uses controlled category aliases.
    category_aliases = {
        "medical kits": [
            "medical supplies",
            "medical equipment",
            "medical"
        ],

        "food and drinking water": [
            "food and water",
            "food supplies",
            "water supplies"
        ],

        "rescue boats": [
            "water rescue equipment",
            "rescue equipment"
        ],

        "life jackets": [
            "water safety equipment",
            "safety equipment"
        ],

        "emergency communication equipment": [
            "communication equipment",
            "communication devices"
        ],

        "fire engines": [
            "firefighting equipment"
        ],

        "fire extinguishers": [
            "firefighting equipment"
        ],

        "water tankers": [
            "water supply equipment"
        ],

        "ambulances": [
            "medical transport"
        ],

        "heavy equipment": [
            "heavy machinery",
            "construction equipment"
        ],

        "temporary shelters": [
            "shelter supplies",
            "shelter equipment"
        ],

        "emergency shelters": [
            "shelter supplies",
            "shelter equipment"
        ],

        "protective masks": [
            "protective equipment",
            "safety equipment"
        ]
    }

    allowed_categories = category_aliases.get(
        recommendation_key,
        []
    )

    return phrase_matches(category, allowed_categories)


# ------------------------------------------------------------
# AGENT 1: DISASTER DETECTION AGENT
# ------------------------------------------------------------

def detection_agent(disaster):

    disaster_type = safe_text(disaster.disaster_type)
    severity = safe_text(disaster.severity, "Medium")
    location = safe_text(disaster.location, "Unknown location")

    return {
        "disaster_id": disaster.id,
        "disaster_type": disaster_type,
        "severity": severity,
        "location": location,

        "description": (
            f"A {severity} severity {disaster_type} "
            f"incident has been reported at {location}."
        ),

        "detected": True,
        "status": "Analysis completed"
    }


# ------------------------------------------------------------
# AGENT 2: RISK ASSESSMENT AGENT
# ------------------------------------------------------------

def risk_assessment_agent(disaster):

    severity = normalize(disaster.severity)
    disaster_type = normalize(disaster.disaster_type)
    description = normalize(disaster.description)

    severity_scores = {
        "low": 20,
        "medium": 45,
        "high": 70,
        "critical": 85
    }

    risk_score = severity_scores.get(severity, 40)

    type_scores = {
        "earthquake": 15,
        "tsunami": 15,
        "cyclone": 12,
        "landslide": 10,
        "flood": 8,
        "fire": 8,
        "volcanic eruption": 12
    }

    for name, points in type_scores.items():
        if name in disaster_type:
            risk_score += points
            break

    danger_keywords = [
        "trapped",
        "collapsed",
        "missing",
        "injured",
        "severe",
        "destroyed",
        "stranded",
        "casualties",
        "damaged"
    ]

    detected_dangers = [
        word for word in danger_keywords
        if word in description
    ]

    risk_score += min(len(detected_dangers) * 5, 15)
    risk_score = min(max(risk_score, 0), 100)

    if risk_score >= 90:

        risk_level = "Critical"

        recommendation = (
            "Immediate emergency response, evacuation assessment "
            "and coordinated rescue planning are recommended."
        )

    elif risk_score >= 70:

        risk_level = "High"

        recommendation = (
            "Prioritize rescue planning and prepare appropriate "
            "emergency resources."
        )

    elif risk_score >= 40:

        risk_level = "Moderate"

        recommendation = (
            "Monitor the incident and keep response resources ready."
        )

    else:

        risk_level = "Low"

        recommendation = (
            "Continue monitoring and maintain basic preparedness."
        )

    return {
        "risk_score": risk_score,
        "risk_level": risk_level,
        "detected_danger_keywords": detected_dangers,
        "recommendation": recommendation,

        "risk_method": "Rule-based preliminary assessment",

        "risk_note": (
            "This score is an indicative prioritization estimate, "
            "not an official hazard prediction."
        ),

        "status": "Analysis completed"
    }


# ------------------------------------------------------------
# AGENT 3: RESOURCE ALLOCATION AGENT
# ------------------------------------------------------------

def resource_allocation_agent(
    disaster,
    risk=None,
    inventory=None,
    teams=None
):

    disaster_type = normalize(disaster.disaster_type)

    risk_level = (
        risk.get("risk_level", "Moderate")
        if risk else "Moderate"
    )

    priority_mapping = {
        "critical": "Critical",
        "high": "Urgent",
        "moderate": "High",
        "low": "Normal"
    }

    priority = priority_mapping.get(
        risk_level.lower(),
        "High"
    )

    resource_mapping = {

        "flood": [
            "Rescue Boats",
            "Life Jackets",
            "Medical Kits",
            "Food and Drinking Water",
            "Rescue Teams"
        ],

        "fire": [
            "Fire Engines",
            "Fire Extinguishers",
            "Water Tankers",
            "Medical Kits",
            "Rescue Teams"
        ],

        "earthquake": [
            "Search and Rescue Teams",
            "Medical Kits",
            "Ambulances",
            "Heavy Equipment",
            "Temporary Shelters"
        ],

        "landslide": [
            "Excavators",
            "Search and Rescue Teams",
            "Medical Kits",
            "Ambulances",
            "Temporary Shelters"
        ],

        "cyclone": [
            "Emergency Shelters",
            "Food and Drinking Water",
            "Medical Kits",
            "Rescue Teams",
            "Communication Equipment"
        ],

        "tsunami": [
            "Rescue Boats",
            "Life Jackets",
            "Emergency Shelters",
            "Medical Kits",
            "Rescue Teams"
        ],

        "volcanic eruption": [
            "Protective Masks",
            "Medical Kits",
            "Emergency Shelters",
            "Rescue Teams",
            "Communication Equipment"
        ]
    }

    recommended = [
        "Rescue Teams",
        "Medical Kits",
        "Ambulances",
        "Food and Drinking Water",
        "Emergency Shelters"
    ]

    for name, resources in resource_mapping.items():

        if name in disaster_type:
            recommended = list(resources)
            break

    if risk_level.lower() in ["critical", "high"]:
        recommended.append("Emergency Communication Equipment")

    # Remove duplicate recommendations while preserving order.
    recommended = list(dict.fromkeys(recommended))

    inventory = inventory or []
    teams = teams or []

    # Separate available and unavailable inventory.

    available_inventory = [
        item for item in inventory
        if safe_int(item.get("available_quantity")) > 0
    ]

    unavailable_inventory = [
        item for item in inventory
        if safe_int(item.get("available_quantity")) <= 0
    ]

    # Classify rescue teams by their actual database status.

    available_teams = [
        team for team in teams
        if normalize(team.get("status")) == "available"
    ]

    deployed_teams = [
        team for team in teams
        if normalize(team.get("status")) == "deployed"
    ]

    unavailable_teams = [
        team for team in teams
        if normalize(team.get("status")) not in [
            "available",
            "deployed"
        ]
    ]

    # Match inventory against specific resource recommendations.

    matching_inventory = []

    matched_item_keys = set()

    for recommendation in recommended:

        if normalize(recommendation) in TEAM_RECOMMENDATIONS:
            continue

        for item in available_inventory:

            if not match_inventory_item(recommendation, item):
                continue

            item_id = item.get("id")

            # Avoid adding the same inventory item twice
            # for the same recommendation.
            match_key = (
                item_id,
                normalize(recommendation)
            )

            if match_key in matched_item_keys:
                continue

            matched_item_keys.add(match_key)

            score = location_match_score(
                disaster.location,
                item.get("location")
            )

            matching_inventory.append({
                **item,

                "matched_recommendation": recommendation,

                "location_relevance": score,

                "location_match": (
                    "Same location"
                    if score >= 2
                    else "Other location"
                )
            })

    # Sort matching inventory by location relevance first.

    matching_inventory.sort(
        key=lambda item: (
            item.get("location_relevance", 0),
            safe_int(item.get("available_quantity"))
        ),
        reverse=True
    )

    # Build a coverage report for each recommended resource.

    resource_coverage = []

    for recommendation in recommended:

        if normalize(recommendation) in TEAM_RECOMMENDATIONS:

            resource_coverage.append({
                "resource": recommendation,
                "managed_by": "Rescue Planning Agent",
                "availability_status": (
                    "Available teams found"
                    if available_teams
                    else "No available teams"
                ),
                "matching_inventory_count": 0,
                "available_quantity_total": 0
            })

            continue

        matched_items = [
            item for item in matching_inventory
            if normalize(item.get("matched_recommendation"))
            == normalize(recommendation)
        ]

        quantity_total = sum(
            safe_int(item.get("available_quantity"))
            for item in matched_items
        )

        if matched_items:

            availability_status = "Available in inventory"

        else:

            availability_status = "Not found in available inventory"

        resource_coverage.append({
            "resource": recommendation,
            "managed_by": "Resource Allocation Agent",
            "availability_status": availability_status,
            "matching_inventory_count": len(matched_items),
            "available_quantity_total": quantity_total
        })

    return {

        "priority": priority,

        "risk_level_received": risk_level,

        "recommended_resources": recommended,

        "available_inventory": available_inventory,

        "unavailable_inventory": unavailable_inventory,

        "matching_inventory": matching_inventory,

        "resource_coverage": resource_coverage,

        "available_inventory_count": len(available_inventory),

        "unavailable_inventory_count": len(unavailable_inventory),

        "matching_inventory_count": len(matching_inventory),

        "available_rescue_teams": available_teams,

        "deployed_rescue_teams": deployed_teams,

        "unavailable_rescue_teams": unavailable_teams,

        "available_team_count": len(available_teams),

        "deployed_team_count": len(deployed_teams),

        "unavailable_team_count": len(unavailable_teams),

        "allocation_note": (
            "Recommendations use the current database inventory "
            "and team availability. Actual allocation requires "
            "administrator approval."
        ),

        "status": "Analysis completed"
    }


# ------------------------------------------------------------
# AGENT 4: RESCUE PLANNING AGENT
# ------------------------------------------------------------

def rescue_planning_agent(
    disaster,
    risk,
    resources,
    teams=None
):

    disaster_type = normalize(disaster.disaster_type)

    risk_level = risk.get("risk_level", "Moderate")

    teams = teams or []

    rescue_strategies = {

        "flood": [
            "Identify flooded and waterlogged areas.",
            "Prioritize stranded people and vulnerable residents.",
            "Prepare water rescue and evacuation operations.",
            "Coordinate medical support and emergency shelters."
        ],

        "earthquake": [
            "Identify damaged buildings and affected locations.",
            "Prioritize search and rescue operations.",
            "Coordinate medical assistance for injured people.",
            "Prepare temporary shelters and essential supplies."
        ],

        "fire": [
            "Identify affected buildings and surrounding danger zones.",
            "Coordinate fire response and rescue operations.",
            "Prioritize evacuation and medical assistance.",
            "Prevent access to affected hazardous areas."
        ],

        "landslide": [
            "Identify affected roads and unstable terrain.",
            "Prioritize search and rescue operations.",
            "Coordinate medical support and evacuation.",
            "Keep heavy equipment ready for rescue operations."
        ],

        "cyclone": [
            "Monitor affected areas and weather-related risks.",
            "Prioritize evacuation from exposed locations.",
            "Prepare emergency shelters and essential supplies.",
            "Coordinate communication and medical support."
        ],

        "tsunami": [
            "Prioritize movement away from coastal danger zones.",
            "Coordinate evacuation towards safer elevated areas.",
            "Prepare emergency shelters and medical support.",
            "Follow official tsunami warnings and instructions."
        ],

        "volcanic eruption": [
            "Monitor official volcanic activity and hazard advisories.",
            "Identify areas affected by ash or other volcanic hazards.",
            "Coordinate evacuation according to official guidance.",
            "Prepare protective equipment and medical assistance."
        ]
    }

    strategy = [
        "Assess the affected area.",
        "Identify people requiring emergency assistance.",
        "Coordinate available rescue teams.",
        "Prepare emergency medical and shelter support."
    ]

    for name, actions in rescue_strategies.items():

        if name in disaster_type:
            strategy = actions
            break

    # Rank available teams using location relevance and team size.

    available_teams = resources.get(
        "available_rescue_teams",
        []
    )

    ranked_teams = sorted(
        available_teams,

        key=lambda team: (
            location_match_score(
                disaster.location,
                team.get("location")
            ),
            safe_int(team.get("members_count"))
        ),

        reverse=True
    )

    recommended_teams = [

        {
            "team_id": team.get("id"),

            "team_name": team.get("team_name"),

            "team_leader": team.get("team_leader"),

            "members_count": safe_int(
                team.get("members_count")
            ),

            "location": team.get("location"),

            "status": team.get("status"),

            "location_match": (
                "Same location"
                if location_match_score(
                    disaster.location,
                    team.get("location")
                ) >= 2
                else "Other location"
            ),

            "recommendation": (
                "Available for administrator review; "
                "not automatically deployed."
            )
        }

        for team in ranked_teams[:5]
    ]

    available_count = len(available_teams)

    deployed_teams = resources.get(
        "deployed_rescue_teams",
        []
    )

    unavailable_teams = resources.get(
        "unavailable_rescue_teams",
        []
    )

    deployed_count = len(deployed_teams)

    unavailable_count = len(unavailable_teams)

    # Determine response level.

    if risk_level == "Critical":

        response_level = "Immediate emergency coordination"

    elif risk_level == "High":

        response_level = "Urgent rescue coordination"

    elif risk_level == "Moderate":

        response_level = "Prepared response"

    else:

        response_level = "Routine monitoring"

    # Generate accurate team recommendations.

    if available_count > 0:

        team_recommendation = (
            f"{available_count} rescue team(s) are currently available. "
            "Review the recommended teams and obtain administrator "
            "approval before deployment."
        )

    elif deployed_count > 0:

        team_recommendation = (
            f"No rescue teams are currently available. "
            f"All {deployed_count} registered deployed team(s) "
            "are already marked as deployed. Review their operational "
            "status before assigning additional work."
        )

    elif unavailable_count > 0:

        team_recommendation = (
            "No rescue teams are currently available. "
            "Registered teams are marked unavailable. "
            "Review their status and readiness."
        )

    else:

        team_recommendation = (
            "No rescue teams are registered in the database. "
            "Register and verify rescue teams before planning deployment."
        )

    # Build an inventory readiness summary.

    resource_coverage = resources.get(
        "resource_coverage",
        []
    )

    available_resource_count = sum(
        1 for item in resource_coverage
        if item.get("availability_status") == "Available in inventory"
    )

    missing_resources = [
        item.get("resource")
        for item in resource_coverage
        if item.get("availability_status")
        == "Not found in available inventory"
    ]

    if missing_resources:

        inventory_recommendation = (
            "Some recommended resources were not found in available "
            "inventory. Review the resource coverage report and "
            "arrange supplies where necessary."
        )

    else:

        inventory_recommendation = (
            "All inventory-managed recommendations have matching "
            "available stock. Verify quantities and suitability "
            "before allocation."
        )

    return {

        "response_level": response_level,

        "rescue_strategy": strategy,

        "recommended_teams": recommended_teams,

        "recommended_team_count": len(recommended_teams),

        "available_team_count": available_count,

        "deployed_team_count": deployed_count,

        "unavailable_team_count": unavailable_count,

        "deployed_team_details": deployed_teams,

        "unavailable_team_details": unavailable_teams,

        "team_recommendation": team_recommendation,

        "inventory_readiness": {
            "matched_resource_count": available_resource_count,
            "recommended_resource_count": len(resource_coverage),
            "missing_resources": missing_resources,
            "recommendation": inventory_recommendation
        },

        "rescue_plan_note": (
            "This is an AI-generated preliminary rescue plan. "
            "Verify local conditions, official warnings and "
            "available emergency services before taking action. "
            "Team deployment and resource allocation require "
            "administrator approval."
        ),

        "status": "Planning completed"
    }


# ------------------------------------------------------------
# AGENT 5: COMMUNICATION AGENT
# ------------------------------------------------------------

def communication_agent(disaster, risk, resources):

    disaster_type = safe_text(disaster.disaster_type)

    location = safe_text(
        disaster.location,
        "Unknown location"
    )

    risk_level = risk["risk_level"]

    priority = resources["priority"]

    available_team_count = resources.get(
        "available_team_count",
        0
    )

    deployed_team_count = resources.get(
        "deployed_team_count",
        0
    )

    if risk_level == "Critical":

        urgency = "CRITICAL EMERGENCY"

        instruction = (
            "Immediate emergency assessment and coordinated "
            "response are recommended."
        )

    elif risk_level == "High":

        urgency = "HIGH PRIORITY ALERT"

        instruction = (
            "Initiate urgent response coordination and review "
            "emergency resource availability."
        )

    elif risk_level == "Moderate":

        urgency = "EMERGENCY MONITORING ALERT"

        instruction = (
            "Monitor the affected area and keep response "
            "resources ready."
        )

    else:

        urgency = "GENERAL SAFETY ALERT"

        instruction = (
            "Continue monitoring and follow official safety guidance."
        )

    message = (
        f"{urgency}: A {disaster_type} incident has been "
        f"reported at {location}. "
        f"Risk level: {risk_level}. "
        f"Response priority: {priority}. "
        f"{instruction} "
    )

    if available_team_count == 0 and deployed_team_count > 0:

        message += (
            f"Currently, {deployed_team_count} registered rescue "
            "team(s) are marked as deployed. Verify team availability "
            "before assigning additional operations. "
        )

    elif available_team_count > 0:

        message += (
            f"{available_team_count} rescue team(s) are marked "
            "available for administrator review. "
        )

    else:

        message += (
            "No available rescue teams are currently registered. "
        )

    message += (
        "Residents should follow official emergency instructions "
        "and avoid affected areas."
    )

    return {

        "alert_level": urgency,

        "alert_message": message,

        "recommended_instruction": instruction,

        "status": "Alert generated"
    }


# ------------------------------------------------------------
# MULTI-AGENT COORDINATOR
# ------------------------------------------------------------

def run_multi_agent_analysis(
    disaster,
    inventory=None,
    teams=None
):

    inventory = inventory or []
    teams = teams or []

    # STEP 1: DETECTION AGENT

    detection = detection_agent(disaster)

    # STEP 2: RISK ASSESSMENT AGENT

    risk = risk_assessment_agent(disaster)

    # STEP 3: RESOURCE ALLOCATION AGENT

    resources = resource_allocation_agent(
        disaster,
        risk,
        inventory,
        teams
    )

    # STEP 4: RESCUE PLANNING AGENT

    rescue = rescue_planning_agent(
        disaster,
        risk,
        resources,
        teams
    )

    # STEP 5: COMMUNICATION AGENT

    communication = communication_agent(
        disaster,
        risk,
        resources
    )

    # STEP 6: COORDINATION SUMMARY

    coordination_summary = {

        "disaster_detected": detection["disaster_type"],

        "risk_level": risk["risk_level"],

        "risk_score": risk["risk_score"],

        "response_priority": resources["priority"],

        "resource_count": len(
            resources["recommended_resources"]
        ),

        "available_inventory_count": (
            resources["available_inventory_count"]
        ),

        "matching_inventory_count": (
            resources["matching_inventory_count"]
        ),

        "available_team_count": (
            resources["available_team_count"]
        ),

        "deployed_team_count": (
            resources["deployed_team_count"]
        ),

        "recommended_team_count": (
            rescue["recommended_team_count"]
        ),

        "rescue_response_level": rescue["response_level"],

        "communication_status": communication["status"],

        "coordinator_status": (
            "All five agents completed successfully"
        )
    }

    # STEP 7: DYNAMIC NEXT ACTIONS

    next_actions = [
        "Review the disaster detection result.",
        "Evaluate the risk assessment and risk score."
    ]

    next_actions.extend(
        rescue["rescue_strategy"]
    )

    # Inventory availability.

    if resources["available_inventory_count"] > 0:

        next_actions.append(
            "Review available emergency inventory for possible allocation."
        )

    else:

        next_actions.append(
            "No emergency inventory is currently available. "
            "Review resource availability."
        )

    # Resource matching.

    if resources["matching_inventory_count"] > 0:

        next_actions.append(
            "Review the matched inventory and verify resource "
            "quantities and locations."
        )

    else:

        next_actions.append(
            "No matching inventory was found for the recommended "
            "resources. Review and arrange the required supplies."
        )

    # Rescue team availability.

    if resources["available_team_count"] > 0:

        next_actions.append(
            "Review recommended rescue teams for possible deployment."
        )

    elif resources["deployed_team_count"] > 0:

        next_actions.append(
            "All registered rescue teams are currently marked as "
            "deployed. Review their operational status and availability."
        )

    elif resources["unavailable_team_count"] > 0:

        next_actions.append(
            "Registered rescue teams are currently unavailable. "
            "Review their readiness and deployment status."
        )

    else:

        next_actions.append(
            "No rescue teams are registered. Register verified "
            "rescue teams before planning deployment."
        )

    # Rescue planning inventory warnings.

    missing_resources = rescue.get(
        "inventory_readiness",
        {}
    ).get("missing_resources", [])

    if missing_resources:

        next_actions.append(
            "Arrange missing recommended resources: "
            + ", ".join(missing_resources)
            + "."
        )

    # Communication and approval.

    next_actions.extend([

        "Review the communication alert.",

        "Obtain administrator approval before actual resource allocation.",

        "Obtain administrator approval before rescue team deployment.",

        "Follow official emergency response procedures."
    ])

    # STEP 8: FINAL RESPONSE

    return {

        "disaster_id": disaster.id,

        "location": disaster.location,

        "detection_agent": detection,

        "risk_assessment_agent": risk,

        "resource_allocation_agent": resources,

        "rescue_planning_agent": rescue,

        "communication_agent": communication,

        "coordination_summary": coordination_summary,

        "next_actions": next_actions,

        "overall_status": "Analysis completed"
    }
