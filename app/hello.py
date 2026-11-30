
import boto3

from pathlib import Path
from botocore.exceptions import ClientError, NoCredentialsError


# --------------------------------------------------
# Configuration
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent

AWS_REGION = "ap-south-1"
MODEL_ID = "apac.amazon.nova-pro-v1:0"

SYSTEM_PROMPT_FILE = BASE_DIR / "prompts" / "system.md"

USER_MESSAGE = "I want my money back?"


# --------------------------------------------------
# Load system prompt
# --------------------------------------------------

def load_system_prompt():

    if not SYSTEM_PROMPT_FILE.exists():
        raise FileNotFoundError(
            f"System prompt file not found: {SYSTEM_PROMPT_FILE}"
        )

    system_prompt = SYSTEM_PROMPT_FILE.read_text(
        encoding="utf-8"
    ).strip()

    if not system_prompt:
        raise ValueError("System prompt file is empty.")

    return system_prompt


# --------------------------------------------------
# Main execution
# --------------------------------------------------

def main():

    try:

        # Load the winning V2 prompt
        system_prompt = load_system_prompt()

        # Create AWS session using your existing AWS login
        session = boto3.Session(
            region_name=AWS_REGION
        )

        # Create Bedrock Runtime client
        bedrock = session.client(
            service_name="bedrock-runtime",
            region_name=AWS_REGION
        )

        print("AWS Region:", AWS_REGION)
        print("Model ID:", MODEL_ID)
        print("System Prompt:", SYSTEM_PROMPT_FILE.name)

        # Call Amazon Nova using Converse API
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
                            "text": USER_MESSAGE
                        }
                    ]
                }
            ],

            inferenceConfig={
                "maxTokens": 512,
                "temperature": 0.7
            }
        )

        # Extract assistant response
        content_blocks = response["output"]["message"]["content"]

        reply = "\n".join(
            block["text"]
            for block in content_blocks
            if "text" in block
        )

        # Extract token usage
        usage = response.get("usage", {})

        print("\n========== CUSTOMER MESSAGE ==========\n")
        print(USER_MESSAGE)

        print("\n========== NOVA RESPONSE ==========\n")
        print(reply)

        print("\n========== TOKEN USAGE ==========\n")
        print(f"Input tokens:  {usage.get('inputTokens', 0)}")
        print(f"Output tokens: {usage.get('outputTokens', 0)}")
        print(f"Total tokens:  {usage.get('totalTokens', 0)}")

    except NoCredentialsError:
        print("AWS credentials not found. Please run: aws login")

    except FileNotFoundError as error:
        print("Prompt File Error:")
        print(error)

    except ValueError as error:
        print("Prompt Validation Error:")
        print(error)

    except ClientError as error:
        print("AWS Bedrock Error:")
        print(error.response["Error"]["Code"])
        print(error.response["Error"]["Message"])


if __name__ == "__main__":
    main()
