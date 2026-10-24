from pipecat.adapters.schemas.function_schema import FunctionSchema
from pipecat.adapters.schemas.tools_schema import ToolsSchema


UPDATE_CALL_DATA_TOOL = FunctionSchema(
    name="update_call_data",
    description=(
       "Save customer information for the current call. "
        "Call this whenever the customer provides their name, vehicle interest, "
        "budget, location, callback time, or phone number. "
        "The value MUST be stored in English. "
        "If the customer speaks Malayalam, translate the value into natural English "
    ),
    properties={
        "field": {
            "type": "string",
            "description": "The customer information field to save.",
            "enum": [
                "name",
                "vehicle_interest",
                "budget",
                "location",
                "callback_time",
                "phone",
            ],
        },
        "value": {
            "type": "string",
            "description": (
                "The customer's information converted to English. "
                "Always provide this value in English, even when the customer "
            ),
        },
    },
    required=["field", "value"],
)

TOOL_DEFINITIONS = ToolsSchema(
    standard_tools=[UPDATE_CALL_DATA_TOOL]
)