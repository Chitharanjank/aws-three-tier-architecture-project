import os
import urllib.parse

import boto3

s3 = boto3.client("s3")
sns = boto3.client("sns")
TOPIC_ARN = os.environ["SNS_TOPIC_ARN"]


def lambda_handler(event, context):
    for record in event.get("Records", []):
        bucket = record["s3"]["bucket"]["name"]
        key = urllib.parse.unquote_plus(record["s3"]["object"]["key"])
        size = record["s3"]["object"].get("size", 0)
        event_time = record.get("eventTime", "unknown")

        content_type, metadata = "unknown", {}
        try:
            head = s3.head_object(Bucket=bucket, Key=key)
            content_type = head.get("ContentType", content_type)
            metadata = head.get("Metadata", {})
        except Exception as exc:  # notification should still go out
            print(f"head_object failed: {exc}")

        message = (
            "A new image was uploaded.\n\n"
            f"Bucket:       {bucket}\n"
            f"Key:          {key}\n"
            f"Original name:{metadata.get('original-name', 'n/a')}\n"
            f"Uploaded by:  {metadata.get('uploaded-by', 'n/a')}\n"
            f"Size:         {size} bytes ({size / 1024:.1f} KB)\n"
            f"Content type: {content_type}\n"
            f"Event time:   {event_time}\n"
        )
        sns.publish(TopicArn=TOPIC_ARN, Subject="New image uploaded", Message=message)

    return {"status": "ok"}
