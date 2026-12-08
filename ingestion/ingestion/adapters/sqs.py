"""SQS access. `Queue` binds a client to one queue URL so stages work with intent-level operations."""
from __future__ import annotations

from dataclasses import dataclass

import boto3

from ..config import CONFIG


def sqs_client():
    return boto3.client("sqs", endpoint_url=CONFIG.queue.endpoint, region_name=CONFIG.queue.region)


def queue_url(sqs, name: str) -> str:
    return sqs.get_queue_url(QueueName=name)["QueueUrl"]


@dataclass
class Queue:
    sqs: object
    url: str

    @classmethod
    def named(cls, name: str, sqs=None) -> Queue:
        sqs = sqs or sqs_client()
        return cls(sqs, queue_url(sqs, name))

    def send(self, body: str) -> None:
        self.sqs.send_message(QueueUrl=self.url, MessageBody=body)

    def receive(self, max_messages: int = 10, wait_s: int = 10) -> list[dict]:
        resp = self.sqs.receive_message(QueueUrl=self.url, MaxNumberOfMessages=max_messages, WaitTimeSeconds=wait_s,
                                        AttributeNames=["ApproximateReceiveCount"])
        return resp.get("Messages", [])

    def delete(self, receipt: str) -> None:
        """Acknowledge: the message was processed."""
        self.sqs.delete_message(QueueUrl=self.url, ReceiptHandle=receipt)

    def retry_after(self, receipt: str, seconds: int) -> None:
        """Leave the message unacknowledged and make it visible again after `seconds`."""
        self.sqs.change_message_visibility(QueueUrl=self.url, ReceiptHandle=receipt, VisibilityTimeout=seconds)

    def depth(self) -> int:
        """Visible + in-flight messages."""
        attrs = self.sqs.get_queue_attributes(QueueUrl=self.url, AttributeNames=[
            "ApproximateNumberOfMessages", "ApproximateNumberOfMessagesNotVisible"])["Attributes"]
        return sum(int(v) for v in attrs.values())
