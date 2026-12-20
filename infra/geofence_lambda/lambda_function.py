import json
import os
import boto3

sns = boto3.client("sns")
TOPIC_ARN = os.environ["SNS_TOPIC_ARN"]


def lambda_handler(event, context):
    print("EVENT:", json.dumps(event, ensure_ascii=False))
    detail = event.get("detail", {})
    event_type = detail.get("EventType", "UNKNOWN")
    geofence_id = detail.get("GeofenceId", "unknown")
    device_id = detail.get("DeviceId", "unknown")
    sample_time = detail.get("SampleTime", "")

    subject = f"[RouteMate] Pickup Geofence {event_type}"
    message = (
        f"픽업 거점 진입이 감지되었습니다.\n"
        f"- 이벤트: {event_type}\n"
        f"- 지오펜스 ID: {geofence_id}\n"
        f"- 디바이스 ID: {device_id}\n"
        f"- 시각(UTC): {sample_time}\n"
    )
    resp = sns.publish(TopicArn=TOPIC_ARN, Subject=subject, Message=message)
    return {"status": "sent", "messageId": resp["MessageId"]}
