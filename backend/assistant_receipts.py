"""Bounded result projection carried by the caller for conversational follow-ups."""
import time

import jwt
from fastapi import HTTPException
from config import jwt_secret


def issue(user, device_id, response):
    if not isinstance(response, dict) or not response.get("steps"):
        return response
    data = {"workflow": response["workflow_id"], "status":response["workflow_status"], "device":device_id}
    for step in response["steps"]:
        if step.get("action") == "get_system_status" and step.get("status") == "success":
            result = step.get("result", {}).get("data")
            ram = result.get("ram") if isinstance(result, dict) else None
            value = ram.get("available_gb") if isinstance(ram, dict) else None
            if type(value) in (float, int) and 0 <= value <= 10**7:
                data["available_gb"] = round(value, 2)
    proof = jwt.encode({**data, "aud":"deskbuddy-result", "iss":"deskbuddy-assistant",
                        "sub":str(user.id), "ver":user.token_version, "exp":int(time.time()) + 300}, jwt_secret())
    return {**response, "result_context":proof}


def read(user, proof):
    try:
        claims = jwt.decode(proof, jwt_secret(), audience="deskbuddy-result", issuer="deskbuddy-assistant",
                            algorithms=["HS256"], options={"require":["exp","sub","ver"]})
        if claims["sub"] == str(user.id) and claims["ver"] == user.token_version:
            return claims
    except jwt.InvalidTokenError:
        pass
    raise HTTPException(403, "Result context unavailable")
