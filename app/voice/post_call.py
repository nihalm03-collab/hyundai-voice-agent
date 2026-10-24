import aiomysql
import structlog
from app.config import settings
from app.voice.call_buffer import CallBuffer
import httpx
import asyncio
from app.poptalk import POPTALK_VEHICLE_MODELS, send_poptalk_insert
from google import genai
from google.genai import types
import json
import random
from datetime import datetime, timedelta
import pytz
gemini_client = genai.Client(api_key=settings.gemini_api_key)

logger = structlog.get_logger(__name__)

async def send_wtsp_customer(caller_number, customer_name, model_name, location, callback_time):
    if not settings.doubletick_api_key:
        logger.info("WhatsApp notification skipped: DOUBLETICK_API_KEY is not configured")
        return
    try:
        url = "https://public.doubletick.io/whatsapp/message/template"

        headers = {
            "accept": "application/json",
            "content-type": "application/json",
            "Authorization": settings.doubletick_api_key,
        }

        payload = {
            "messages": [
                {
                    "to": "+91" + str(caller_number),
                    "content": {
                        "templateName": "acknowledge_leads",
                        "language": "en",
                        "templateData": {
                        "header": {
                            "type": "IMAGE",
                            "mediaUrl": "https://data-storage.doubletick.io/org_C6p0sRFBBa/templates/dcbe2e5a-6198-4d0e-aa32-2f5ccaf7930c.png",
                            "filename": "dcbe2e5a-6198-4d0e-aa32-2f5ccaf7930c.png"
                        },
                        "body": {
                            "placeholders": [
                            str(customer_name),
                            str(model_name),
                            str(location),
                            str(callback_time)
                            ]
                        }
                        }
                    }
                }
            ]
        }

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                url,
                json=payload,
                headers=headers,
            )

        response.raise_for_status()

        logger.info(
            "WhatsApp message sent",
            phone=caller_number,
            status_code=response.status_code,
        )

    except Exception as e:
        # IMPORTANT:
        # WhatsApp failure should NOT affect call processing
        logger.error(
            "Failed to send WhatsApp message",
            phone=caller_number,
            error=str(e),
        )

# def get_vehicle_model_value(model_name):
#     try:
#         if not model_name:
#             return None
#         model_name = model_name.strip().lower()
#         logger.info("Searching for vehicle model value", model_name=model_name, models=POPTALK_VEHICLE_MODELS)
#         for model in POPTALK_VEHICLE_MODELS:
#             if model["label"].lower() == model_name:
#                 return model["value"]
#         return None
#     except Exception as e:
#         logger.error(
#             "Error in get_vehicle_model_value",
#             model_name=model_name,
#             error=str(e),
#         )
#         return None

def get_vehicle_model_value(model_name):
    try:
        if not model_name:
            return None
        name = model_name.lower().replace("hyundai", "").strip()
        if "creta electric" in name or "creta ev" in name:
            target = "Creta Electric"
        elif "creta n line" in name or "creta nline" in name:
            target = "Creta N Line"
        elif "creta" in name:
            target = "New Creta"
        elif "venue n line" in name or "venue nline" in name:
            # If "new" is also present, use New Venue N Line
            target = "New Venue N Line" if "new venue" in name else "Venue N line"
        elif "venue" in name:
            target = "New Venue"
        elif "i10" in name:
            target = "Grand i10 NIOS"
        elif "i20 n line" in name or "i20 nline" in name:
            target = "i20 N Line"
        elif "i20" in name:
            target = "All New i20"
        elif "verna" in name:
            target = "New Verna"
        else:
            target = name
        for model in POPTALK_VEHICLE_MODELS:
            if model["label"].lower() == target.lower():
                return {
                    "model_id": model["value"],
                    "model_name": model["label"]
                }
        return None
    except Exception as e:
        print("Error in get_vehicle_model:", str(e))
        return None

import random
def generate_call_summary(
    duration,
    ended_reason,
    customer_name,
    customer_phone,
    caller_number,
    model_name,
    location,
    callback_time,
):
    # Different templates for each part of the summary
    opening_templates = [
        "The customer {name} contacted the dealership regarding the {model}.",
        "{name} called to enquire about the {model}.",
        "The customer, {name} called regarding their interest in the {model}.",
        "{name} contacted the dealership to discuss the {model}.",
    ]
    location_templates = [
        "The customer is from {location}.",
        "The enquiry is from {location}.",
        "The customer mentioned that they are based in {location}.",
    ]
    phone_templates = [
        "The customer provided {phone} as their contact number.",
        "The customer's callback contact number is {phone}.",
        "The enquiry can be followed up using {phone}.",
    ]
    called_phone_templates = [
        "The call was received on {phone}.",
        "The customer called from {phone}.",
    ]
    callback_templates = [
        "The customer requested a callback at {callback_time}.",
        "A callback was requested for {callback_time}.",
        "The customer asked to be contacted again at {callback_time}.",
    ]
    duration_templates = [
        "The call lasted {duration} seconds.",
        "The total call duration was {duration} seconds.",
        "The conversation lasted approximately {duration} seconds.",
    ]
    ending_templates = [ "The call ended with the status '{reason}'.", "The conversation ended with the status '{reason}'.", "The call was completed with the end status recorded as '{reason}'.", ]
    sentences = []
    # Opening
    if customer_name and model_name:
        sentences.append(
            random.choice(opening_templates).format(
                name=customer_name,
                model=model_name,
            )
        )
    elif customer_name:
        sentences.append(
            f"{customer_name} contacted the dealership regarding a vehicle enquiry."
        )
    elif model_name:
        sentences.append(
            f"The customer contacted the dealership regarding the {model_name}."
        )
    else:
        sentences.append(
            "The customer contacted the dealership regarding a vehicle enquiry."
        )
    # Location
    if location:
        sentences.append(
            random.choice(location_templates).format(location=location)
        )
    # Customer phone
    if caller_number:
        sentences.append(
            random.choice(called_phone_templates).format(phone=caller_number)
        )
    # Customer callback phone
    if customer_phone:
        sentences.append(
            random.choice(phone_templates).format(
                phone=customer_phone
            )
        )
    # Callback
    if callback_time:
        sentences.append(
            random.choice(callback_templates).format(
                callback_time=callback_time
            )
        )
    # Duration
    if duration is not None:
        sentences.append(
            random.choice(duration_templates).format(
                duration=duration
            )
        )
    # End reason
    if ended_reason:
        sentences.append(
            random.choice(ending_templates).format(reason=ended_reason)
        )
    # Convert into one paragraph
    return " ".join(sentences)


def gemini_get_fields(transcript_text: str, current_phone: str) -> dict:
    IST = pytz.timezone("Asia/Kolkata")
    now = datetime.now(IST)
    today = now.strftime("%A, %d-%m-%Y")
    prompt = f"""
You are a customer data extraction system for Popular Hyundai.
Extract customer information from the following voice-call transcript.
The conversation can contain Malayalam, English, or a mixture of both.
CURRENT CALLING PHONE NUMBER: {current_phone}
If the name or location is provided in Malayalam, STRICTLY always transliterate it into English/Latin script and never return Malayalam script in the output.

Extract these fields:
- name
- callback_phone
- vehicle_interest
- location
- callback_time
- budget
- purpose

IMPORTANT RULES:
1. Return ONLY valid JSON.
2. Do not return markdown or explanations.
3. If a value is not explicitly available, return null.
4. NEVER invent, guess, or infer missing information.
5. Understand Malayalam.
6. Extract customer information primarily from CUSTOMER statements.
7. Agent statements must not be treated as customer-provided information.

CALLBACK_PHONE RULES:
- If the customer explicitly provides a different phone number for the callback,
  extract that number.
- If the customer explicitly confirms that the current calling number
  should be used, return the CURRENT CALLING PHONE NUMBER.
- Examples of confirmation include:
  - "Yes, call on this number."
  - "അതെ, ഈ നമ്പറിൽ വിളിച്ചോളൂ."
  - "ഇതേ നമ്പറിൽ വിളിച്ചാൽ മതി."
- If the customer does not provide or confirm any callback number, return null.
- NEVER assume that the current calling number should be used unless the
  customer explicitly confirms it.

FIELD RULES:
name:
- Extract the customer's name.
- Normalize obvious spelling variations if clear.

vehicle_interest:
- Extract the Hyundai vehicle/model.
- Normalize obvious Malayalam vehicle names.
- Example: "എക്സ്റ്റർ" -> "Hyundai Exter".

location:
- Extract customer's location.
- If locality and district are available, combine them.
- Example: "വൈറ്റിലെ, എറണാകുളം" -> "Vyttila, Ernakulam".

callback_time:
- Extract requested callback date and time.
- Resolve relative dates such as "tomorrow", "today", etc.
- Today's date is {today}.

- If the customer provides ONLY a time with no date reference
  (e.g. "10 AM", "at 10", "10 മണിക്ക്"):
    - If that time has not yet passed today, use TODAY.
    - If that time has already passed today, use TOMORROW.
- Never assume TOMORROW for a time-only request when the requested
  time is still upcoming today.

- Return exactly:
  YYYY-MM-DD HH:MM AM/PM

budget:
- Extract customer's stated budget.
- Preserve amount and currency where possible.

purpose:
- Classify it as exactly one of: "sales", "service", or "other". Use "sales" for vehicle purchase/enquiry/booking/test-drive/quotation related calls, "service" for servicing/repair/maintenance related calls, and "other" when it doesn't clearly fit either category
-Determine this from the customer's primary intent.

Return exactly:
{{
    "name": null,
    "callback_phone": null,
    "vehicle_interest": null,
    "location": null,
    "callback_time": null,
    "budget": null,
    "purpose": null
}}

TRANSCRIPT:
{transcript_text}
"""
    try:
        response = gemini_client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json"
            )
        )
        data = json.loads(response.text)
        # Make sure all expected keys exist
        default_data = {
            "name": None,
            "callback_phone": None,
            "vehicle_interest": None,
            "location": None,
            "callback_time": None,
            "budget": None,
            "purpose": None
        }
        default_data.update(data)
        return default_data
    except Exception as e:
        logger.error("Gemini field extraction failed", error=str(e))
        return {
            "name": None,
            "callback_phone": None,
            "vehicle_interest": None,
            "location": None,
            "callback_time": None,
            "budget": None,
            "purpose": None
        }

async def save_caller_to_db(call_sid:str, caller_number:str, buffer: CallBuffer, ended_at: datetime) -> None:
    print("Saved to DB")
    conn = None
    try:
        try:
            logger.info("Received data: %s", call_sid)
            logger.info("Received data: %s", caller_number)
            transcript_text = buffer.build_transcript_text()
            data = gemini_get_fields(transcript_text, caller_number)
            customer_name = data.get("name")
            customer_phone = data.get("callback_phone")
            location = data.get("location")
            callback_time = data.get("callback_time")
            budget = data.get("budget")
            model_info = get_vehicle_model_value(data.get("vehicle_interest"))
            model_id = model_info["model_id"] if model_info else None
            new_model_name = model_info["model_name"] if model_info else None
            duration = int((ended_at - buffer.started_at).total_seconds())
            call_purpose = data.get("purpose").capitalize()
        except Exception as e:
            logger.exception(
                "Error extracting data for DB save",
                call_sid=data.get("call_sid") if data else None,
                error=str(e),
            )
            return

        if not settings.mysql_host or not settings.mysql_user or not settings.mysql_db:
            logger.debug("Skipping call persistence: MySQL is not configured")
            return
        conn = await aiomysql.connect(
            host=settings.mysql_host,
            port=settings.mysql_port,
            user=settings.mysql_user,
            password=settings.mysql_password,
            db=settings.mysql_db,
        )
        if call_purpose.strip().lower() == "service":
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO tran_voice_summarydata (
                        id,
                        started_at,
                        ended_at,
                        duration_seconds,
                        status,
                        transcript,
                        llm_input_tokens,
                        llm_output_tokens,
                        tts_characters,
                        stt_audio_seconds,
                        extension,
                        call_category,
                        phone
                    )
                    VALUES (
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s
                    )
                    ON DUPLICATE KEY UPDATE
                        started_at = VALUES(started_at),
                        ended_at = VALUES(ended_at),
                        duration_seconds = VALUES(duration_seconds),
                        status = VALUES(status),
                        transcript = VALUES(transcript),
                        llm_input_tokens = VALUES(llm_input_tokens),
                        llm_output_tokens = VALUES(llm_output_tokens),
                        tts_characters = VALUES(tts_characters),
                        stt_audio_seconds = VALUES(stt_audio_seconds),
                        extension = VALUES(extension),
                        call_category = VALUES(call_category),
                        phone = VALUES(phone)
                    """,
                    (
                        call_sid,
                        buffer.started_at,
                        ended_at,
                        duration,
                        buffer.end_reason,
                        transcript_text,
                        buffer.llm_input_tokens,
                        buffer.llm_output_tokens,
                        buffer.tts_characters,
                        buffer.stt_audio_seconds,
                        buffer.extension_number,
                        'Service',
                        caller_number
                    ),
                )
                logger.info("First table insert successful")
                # ------------------------------------------
                # Insert into SECOND TABLE
                # ------------------------------------------
                SERVICE_CALL_PHRASES = [
                    "The customer called to inquire about service.",
                    "The customer called regarding a service-related query.",
                    "The customer contacted us to know more about service.",
                    "The customer called to enquire about vehicle service.",
                    "The customer reached out regarding their vehicle service.",
                    "The customer called with a service enquiry.",
                    "The customer contacted us regarding a service requirement.",
                    "The customer called to get information about service.",
                    "The customer reached out to discuss a service-related matter.",
                    "The customer called to enquire about servicing their vehicle.",
                    "The customer contacted us for information regarding vehicle service.",
                    "The customer called regarding their vehicle's service needs.",
                ]
                service_summary = random.choice(SERVICE_CALL_PHRASES)
                await cur.execute(
                    """
                    INSERT INTO tran_poptalk_data (Issue, Incident, Agent_Name, Message, `Status`, Call_ID, Phone_Number, started_at)
                    VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s
                    )
                    """,
                    ('Service Enquiry', 'Called regarding Service','AI Agent', service_summary, buffer.end_reason, call_sid, caller_number, buffer.started_at),
                )
                logger.info("Second table insert successful")
                # ------------------------------------------
                await conn.commit()
                logger.info("Database COMMIT successful")
                logger.info(
                    "========== CALL SAVED SUCCESSFULLY | call_sid=%s ==========",
                    call_sid=call_sid,
                )
                # ------------------------------------------
                # Trigger Poptalk API AFTER successful DB save
                # ------------------------------------------
                # asyncio.create_task(
                #     asyncio.to_thread(send_poptalk_insert,data,buffer,model_id, caller_number)
                # )
                # logger.info(
                #     "Poptalk insert task created",
                #     call_sid=call_sid,
                # )
        else:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO tran_voice_summarydata (
                        id,
                        started_at,
                        ended_at,
                        duration_seconds,
                        status,
                        name,
                        callback_phone,
                        phone,
                        vehicle_model,
                        location,
                        callback_time,
                        transcript,
                        llm_input_tokens,
                        llm_output_tokens,
                        tts_characters,
                        stt_audio_seconds,
                        extension,
                        model_id,
                        call_category
                    )
                    VALUES (
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s
                    )
                    ON DUPLICATE KEY UPDATE
                        started_at = VALUES(started_at),
                        ended_at = VALUES(ended_at),
                        duration_seconds = VALUES(duration_seconds),
                        status = VALUES(status),
                        name = VALUES(name),
                        phone = VALUES(phone),
                        callback_phone = VALUES(callback_phone),
                        vehicle_model = VALUES(vehicle_model),
                        location = VALUES(location),
                        callback_time = VALUES(callback_time),
                        transcript = VALUES(transcript),
                        llm_input_tokens = VALUES(llm_input_tokens),
                        llm_output_tokens = VALUES(llm_output_tokens),
                        tts_characters = VALUES(tts_characters),
                        stt_audio_seconds = VALUES(stt_audio_seconds),
                        extension = VALUES(extension),
                        model_id = VALUES(model_id),
                        call_category = VALUES(call_category)
                    """,
                    (
                        call_sid,
                        buffer.started_at,
                        ended_at,
                        duration,
                        buffer.end_reason,
                        customer_name,
                        customer_phone,
                        caller_number,
                        new_model_name,
                        location,
                        callback_time,
                        transcript_text,
                        buffer.llm_input_tokens,
                        buffer.llm_output_tokens,
                        buffer.tts_characters,
                        buffer.stt_audio_seconds,
                        buffer.extension_number,
                        model_id,
                        call_purpose
                    ),
                )
                logger.info("First table insert successful")
                # ------------------------------------------
                # Insert into SECOND TABLE
                # ------------------------------------------
                summary = generate_call_summary(
                    duration=duration,
                    ended_reason=buffer.end_reason,
                    customer_name=customer_name,
                    customer_phone=customer_phone,
                    caller_number=caller_number,
                    model_name=new_model_name,
                    location=location,
                    callback_time=callback_time,
                )
                await cur.execute(
                    """
                    INSERT INTO tran_poptalk_data (Issue, Incident, Customer_Name, Agent_Name, Message, `Status`, Call_ID, Phone_Number, started_at)
                    VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s
                    )
                    """,
                    ('Requested Callback', 'Requested a Callback', customer_name, 'AI Agent', summary, buffer.end_reason, call_sid, caller_number, buffer.started_at),
                )
                logger.info("Second table insert successful")
                # ------------------------------------------

                await conn.commit()

                logger.info("Database COMMIT successful")
                logger.info(
                    "========== CALL SAVED SUCCESSFULLY | call_sid=%s ==========",
                    call_sid=call_sid,
                )

                # ------------------------------------------
                # Trigger WhatsApp AFTER successful DB save
                # ------------------------------------------

                # if caller_number and customer_name and buffer.end_reason == 'completed':
                #     asyncio.create_task(
                #         send_wtsp_customer(caller_number, customer_name, new_model_name, location, callback_time)
                #     )
                #     logger.info(
                #         "WhatsApp task created",
                #         call_sid=call_sid,
                #         phone=caller_number,
                #     )

                # if caller_number and customer_name and call_purpose == 'Service':
                #     # ------------------------------------------
                #     # Trigger Poptalk API AFTER successful DB save
                #     # ------------------------------------------
                #     asyncio.create_task(
                #         asyncio.to_thread(send_poptalk_insert,data,buffer,model_id, caller_number)
                #     )

                #     logger.info(
                #         "Poptalk insert task created",
                #         call_sid=call_sid,
                #     )

    except Exception as e:
        logger.exception(
            "FAILED TO SAVE CALLER",
            call_sid=data.get("call_sid") if data else None,
            error=str(e),
        )

    finally:
        if conn:
            conn.close()
            logger.info("MySQL connection closed")