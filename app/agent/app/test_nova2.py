
import boto3

# Create AWS session using IAM user profile
session = boto3.Session(
    profile_name="ajay.agenticai",
    region_name="ap-southeast-2"
)

# Create Bedrock Runtime client
bedrock = session.client("bedrock-runtime")

# Invoke Amazon Nova Pro
response = bedrock.converse(
    modelId="apac.amazon.nova-pro-v1:0",
    messages=[
        {
            "role": "user",
            "content": [
                {
                    "text": "What is Agentic AI? Explain with an ecommerce example."
                }
            ]
        }
    ],
    inferenceConfig={
        "maxTokens": 300,
        "temperature": 0.3
    }
)

# Extract model response
answer = response["output"]["message"]["content"][0]["text"]

print("Amazon Nova Pro Response:")
print(answer)
