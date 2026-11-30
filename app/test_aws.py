
import boto3

session = boto3.Session(region_name="ap-south-1")

credentials = session.get_credentials()

print("Credentials provider:", credentials.method)

sts = session.client("sts")
identity = sts.get_caller_identity()

print("AWS authentication successful!")
print("Account:", identity["Account"])
print("ARN:", identity["Arn"])
