"""SQS (or ElasticMQ locally) queue depths for the live stats header."""
import boto3
from botocore.config import Config

from ..core.config import settings

# The UI polls stats every few seconds: fail fast instead of boto's default 60 s timeouts and retries.
_FAST = Config(connect_timeout=2, read_timeout=3, retries={"max_attempts": 1})


def queue_depths() -> dict[str, int | None]:
    """{"queue": n, "dlq": n}; None values when the queue service is unreachable."""
    try:
        sqs = boto3.client("sqs", endpoint_url=settings.sqs_endpoint_url, region_name=settings.aws_region,
                           config=_FAST)
        out = {}
        for key, name in (("queue", settings.sqs_queue_name), ("dlq", settings.sqs_dlq_name)):
            url = sqs.get_queue_url(QueueName=name)["QueueUrl"]
            attrs = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["ApproximateNumberOfMessages"])
            out[key] = int(attrs["Attributes"]["ApproximateNumberOfMessages"])
        return out
    except Exception:  # noqa: BLE001 - stats are best effort
        return {"queue": None, "dlq": None}
