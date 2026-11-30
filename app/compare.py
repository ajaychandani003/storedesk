
import boto3
import json
import os
import html

from pathlib import Path
from botocore.exceptions import ClientError, BotoCoreError


# --------------------------------------------------
# Configuration
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent

TICKETS_FILE = BASE_DIR / "tests" / "tickets.jsonl"
PROMPTS_DIR = BASE_DIR / "prompts"
REPORTS_DIR = BASE_DIR / "reports"

REPORT_FILE = REPORTS_DIR / "prompt-compare.md"

AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")

# Current working inference profile.
# Override using STORE_DESK_MODEL_ID if required.
MODEL_ID = os.getenv(
    "STORE_DESK_MODEL_ID",
    "apac.amazon.nova-pro-v1:0",
)

MAX_TOKENS = 700
TEMPERATURE = 0

PROMPT_VARIANTS = {
    "v1": PROMPTS_DIR / "system_v1.txt",
    "v2": PROMPTS_DIR / "system_v2.txt",
    "v3": PROMPTS_DIR / "system_v3.txt",
}


# --------------------------------------------------
# Load tickets
# --------------------------------------------------

def load_tickets():

    tickets = []

    with open(TICKETS_FILE, "r", encoding="utf-8") as file:

        for line_number, line in enumerate(file, start=1):

            if not line.strip():
                continue

            try:
                ticket = json.loads(line)

                if not ticket.get("ticket_id"):
                    raise ValueError("Missing ticket_id")

                if not ticket.get("message"):
                    raise ValueError("Missing message")

                tickets.append(ticket)

            except json.JSONDecodeError as error:

                raise ValueError(
                    f"Invalid JSON on line {line_number}: {error}"
                )

    if not tickets:
        raise ValueError("No valid tickets found.")

    return tickets


# --------------------------------------------------
# Load system prompts
# --------------------------------------------------

def load_prompts():

    prompts = {}

    for version, file_path in PROMPT_VARIANTS.items():

        if not file_path.exists():

            raise FileNotFoundError(
                f"Prompt file not found: {file_path}"
            )

        system_prompt = file_path.read_text(
            encoding="utf-8"
        ).strip()

        if not system_prompt:

            raise ValueError(
                f"Prompt file is empty: {file_path}"
            )

        prompts[version] = system_prompt

    return prompts


# --------------------------------------------------
# Call Amazon Bedrock Converse API
# --------------------------------------------------

def get_model_response(bedrock, system_prompt, user_message):

    try:

        response = bedrock.converse(

            modelId=MODEL_ID,

            system=[
                {
                    "text": system_prompt
                }
            ],

            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "text": user_message
                        }
                    ]
                }
            ],

            inferenceConfig={
                "maxTokens": MAX_TOKENS,
                "temperature": TEMPERATURE
            }
        )

        # Extract model response text
        content_blocks = response["output"]["message"]["content"]

        reply = "\n".join(
            block["text"]
            for block in content_blocks
            if "text" in block
        )

        usage = response.get("usage", {})

        return {
            "success": True,
            "reply": reply,
            "input_tokens": usage.get("inputTokens", 0),
            "output_tokens": usage.get("outputTokens", 0),
            "total_tokens": usage.get("totalTokens", 0),
            "error": None
        }

    except (ClientError, BotoCoreError) as error:

        return {
            "success": False,
            "reply": None,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "error": str(error)
        }


# --------------------------------------------------
# Markdown formatting
# --------------------------------------------------

def markdown_cell(value):

    if value is None:
        return "N/A"

    value = str(value)

    # Escape HTML characters
    value = html.escape(value, quote=False)

    # Escape Markdown table column separator
    value = value.replace("|", "&#124;")

    # Convert line breaks into HTML line breaks
    value = value.replace("\r\n", "\n")
    value = value.replace("\r", "\n")
    value = value.replace("\n", "<br>")

    return value


def format_response(result):

    if not result["success"]:

        return (
            "**ERROR:** "
            + markdown_cell(result["error"])
        )

    reply = markdown_cell(result["reply"])

    # Do not use an unescaped pipe inside a Markdown table cell.
    usage = (
        "<br><br>"
        f"**Tokens:** "
        f"Input: {result['input_tokens']} / "
        f"Output: {result['output_tokens']} / "
        f"Total: {result['total_tokens']}"
    )

    return reply + usage


# --------------------------------------------------
# Generate Markdown report
# --------------------------------------------------

def generate_report(tickets, results):

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    lines = []

    lines.append("# StoreDesk Prompt Comparison")
    lines.append("")

    lines.append(f"- Model ID: `{MODEL_ID}`")
    lines.append(f"- AWS Region: `{AWS_REGION}`")
    lines.append(f"- Temperature: `{TEMPERATURE}`")
    lines.append(f"- Max output tokens: `{MAX_TOKENS}`")
    lines.append(f"- Total tickets: {len(tickets)}")
    lines.append("- Prompt variants: V1, V2, V3")

    lines.append("")

    # Markdown table header
    lines.append(
        "| Ticket | Category | Customer Message | V1 | V2 | V3 |"
    )

    lines.append(
        "|---|---|---|---|---|---|"
    )

    for ticket in tickets:

        # Keep original ticket ID for dictionary lookup
        raw_ticket_id = ticket["ticket_id"]

        # Escape values only for report display
        ticket_id = markdown_cell(raw_ticket_id)

        category = markdown_cell(
            ticket.get("category", "")
        )

        message = markdown_cell(
            ticket.get("message", "")
        )

        # Retrieve results using the original ticket ID
        ticket_results = results[raw_ticket_id]

        v1 = format_response(
            ticket_results["v1"]
        )

        v2 = format_response(
            ticket_results["v2"]
        )

        v3 = format_response(
            ticket_results["v3"]
        )

        lines.append(
            f"| {ticket_id} "
            f"| {category} "
            f"| {message} "
            f"| {v1} "
            f"| {v2} "
            f"| {v3} |"
        )

    # Experiment notes
    lines.append("")

    lines.append("## Experiment Notes")
    lines.append("")

    lines.append(
        "- Temperature is set to 0 for all requests."
    )

    lines.append(
        "- Token usage is recorded for every successful response."
    )

    lines.append(
        "- API errors are recorded in the relevant table cell."
    )

    lines.append(
        "- All tickets are tested against V1, V2 and V3."
    )

    lines.append(
        "- Temperature 0 reduces sampling variability but "
        "does not guarantee identical responses across runs."
    )

    REPORT_FILE.write_text(
        "\n".join(lines),
        encoding="utf-8"
    )

    print("\n" + "=" * 55)
    print("REPORT GENERATED SUCCESSFULLY")
    print("=" * 55)

    print(f"Location: {REPORT_FILE}")


# --------------------------------------------------
# Main execution
# --------------------------------------------------

def main():

    if not MODEL_ID:

        raise ValueError(
            "Set STORE_DESK_MODEL_ID to your Bedrock "
            "inference profile ID before running."
        )

    print("=" * 55)
    print("STOREDESK PROMPT COMPARISON")
    print("=" * 55)

    print(f"Model: {MODEL_ID}")
    print(f"Region: {AWS_REGION}")
    print(f"Temperature: {TEMPERATURE}")

    # Load tickets and prompts
    tickets = load_tickets()
    prompts = load_prompts()

    print(f"\nTickets loaded: {len(tickets)}")
    print(f"Prompts loaded: {len(prompts)}")

    # Create Bedrock client
    session = boto3.Session(
        region_name=AWS_REGION
    )

    bedrock = session.client(
        service_name="bedrock-runtime",
        region_name=AWS_REGION
    )

    results = {}

    total_calls = len(tickets) * len(prompts)
    current_call = 0

    # Execute every ticket against every prompt
    for ticket in tickets:

        ticket_id = ticket["ticket_id"]
        user_message = ticket["message"]

        results[ticket_id] = {}

        print(f"\nProcessing {ticket_id}...")

        for version, system_prompt in prompts.items():

            current_call += 1

            print(
                f"  [{current_call}/{total_calls}] "
                f"Running {version.upper()}..."
            )

            result = get_model_response(
                bedrock,
                system_prompt,
                user_message
            )

            results[ticket_id][version] = result

            if result["success"]:

                print(
                    f"    Input: {result['input_tokens']} | "
                    f"Output: {result['output_tokens']} | "
                    f"Total: {result['total_tokens']}"
                )

                # Display a short response preview
                preview = result["reply"].replace("\n", " ")

                print(
                    f"    Response: {preview[:150]}..."
                )

            else:

                print(
                    f"    Failed: {result['error']}"
                )

    # Generate final report
    generate_report(tickets, results)

    print("\nExperiment completed.")


if __name__ == "__main__":
    main()
