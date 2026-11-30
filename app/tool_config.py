
TOOL_CONFIG = {
    "tools": [
        {
            "toolSpec": {
                "name": "get_order",
                "description": "Use this tool when you need to retrieve the details of a specific customer order using its order ID.",
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "order_id": {
                                "type": "string",
                                "description": "The unique ID of the order to retrieve."
                            }
                        },
                        "required": ["order_id"],
                        "additionalProperties": False
                    }
                }
            }
        },
        {
            "toolSpec": {
                "name": "list_customer_orders",
                "description": "Use this tool when you need to find all orders associated with a customer's email address.",
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "email": {
                                "type": "string",
                                "description": "The customer's registered email address."
                            }
                        },
                        "required": ["email"],
                        "additionalProperties": False
                    }
                }
            }
        },
        {
            "toolSpec": {
                "name": "check_return_eligibility",
                "description": "Use this tool when you need to determine whether a specific order is eligible for return under the 30-day return window and final-sale restrictions.",
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "order_id": {
                                "type": "string",
                                "description": "The unique ID of the order to check for return eligibility."
                            }
                        },
                        "required": ["order_id"],
                        "additionalProperties": False
                    }
                }
            }
        }
    ]
}
