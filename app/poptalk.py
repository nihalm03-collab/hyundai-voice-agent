import requests
from loguru import logger
from datetime import datetime
import re
import aiomysql
from app.config import settings
import pymysql
POPTALK_VEHICLE_MODELS = []

def words_to_number(text):
    text = text.lower().strip()
    units = {
        "lakh": 100_000,
        "lakhs": 100_000,
        "crore": 10_000_000,
        "crores": 10_000_000,
        "thousand": 1_000,
        "million": 1_000_000,
        "billion": 1_000_000_000,
    }
    # Match number + unit, e.g. "10 lakh", "1.5 crore"
    match = re.fullmatch(r"([\d,.]+)\s*(lakh|lakhs|crore|crores|thousand|million|billion)", text)
    if match:
        number = float(match.group(1).replace(",", ""))
        unit = match.group(2)
        result = number * units[unit]
        # Return integer if there's no decimal part
        return int(result) if result.is_integer() else result
    # If already a plain number
    try:
        return int(text.replace(",", ""))
    except ValueError:
        try:
            return float(text.replace(",", ""))
        except ValueError:
            return text

def load_poptalk_vehicle_models():
    global POPTALK_VEHICLE_MODELS
    url = "https://poptalk.populargroup.in/beta/backtyre/api/leads/vehicle-models/1"
    token = settings.poptalk_api_token
    if not token:
        logger.info("Poptalk vehicle model loading skipped: POPtalk token is not configured")
        return
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    try:
        response = requests.get(url, headers=headers, timeout=10)
        save_api_status("Poptalk Vehicle Models", response.status_code, response.text, "")
        logger.info("Poptalk vehicle API status: {}", response.status_code)
        if response.status_code == 200:
            POPTALK_VEHICLE_MODELS.clear()
            POPTALK_VEHICLE_MODELS.extend(response.json().get("data", []))
        else:
            logger.error("Failed to load Poptalk vehicle models: {}", response.text)
    except requests.RequestException as e:
        save_api_status("Poptalk Vehicle Models Exception", "N/A", str(e), "")
        logger.error("Poptalk vehicle API request failed: {}", e)


def send_poptalk_insert(data, buffer, model_id, caller_number):
    callback_dt = datetime.strptime(data.get("callback_time"), "%Y-%m-%d %I:%M %p")
    started_at = buffer.started_at
    url = "https://poptalk.populargroup.in/beta/backtyre/api/aiagent/call-details/inbound"
    token = settings.poptalk_api_token
    if not token:
        logger.info("Poptalk lead insert skipped: POPtalk token is not configured")
        return
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    body = {
        "client_number": caller_number,
        "customer_name": data.get("name"),
        "email": "",
        "remarks": "",
        "alternate_number": data.get("callback_phone") if data.get("callback_phone") and caller_number != data.get("callback_phone") else "",
        "branch": "",
        "place": data.get("location"),
        "sales_officer_id": "",
        "model_id": model_id,
        "appointmentdate": started_at.strftime("%d-%m-%Y"),
        "appointmenttime": started_at.strftime("%H:%M:%S"),
        "sourceid": 77,
        "call_resulotion_id": "",
        "followupdate": callback_dt.strftime("%d-%m-%Y"),
        "followuptime": callback_dt.strftime("%H:%M:%S"),
        "district": "",
        "address": data.get("location"),
        "price": ""
    }
    try:
        response = requests.post(url,headers=headers,json=body,timeout=10)
        save_api_status("Poptalk Insert", response.status_code, response.text, str(body))
        logger.info("Poptalk Insert status: {}",response.status_code)
    except requests.RequestException as e:
        save_api_status("Poptalk Vehicle Insert Exception", "N/A", str(e), str(body))
        logger.error("Poptalk Insert API request failed: {}",e)

def save_api_status(api_name: str, api_status: str, api_response: str, api_data: str = None) -> None:
    if not settings.mysql_host or not settings.mysql_user or not settings.mysql_db:
        logger.debug("Skipping API status persistence: MySQL is not configured")
        return
    conn = None
    try:
        conn = pymysql.connect(
            host=settings.mysql_host,
            port=settings.mysql_port,
            user=settings.mysql_user,
            password=settings.mysql_password,
            database=settings.mysql_db,
        )
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO ai_agent_tran_api_status
                    (API_Name, API_Status, API_Response, API_Data)
                VALUES
                    (%s, %s, %s, %s)
                """,
                (api_name, str(api_status), api_response, api_data),
            )
        conn.commit()
        logger.info(
            "API status saved | API={} | status={}",
            api_name,
            api_status,
        )
    except Exception as e:
        logger.error(
            "Failed to save API status | API={} | error={}",
            api_name,
            e,
        )
    finally:
        if conn:
            conn.close()