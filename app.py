#!/usr/bin/env python3
import os
from typing import Any, Dict, List

import requests
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, generate_latest
from prometheus_client.core import GaugeMetricFamily
from wsgiref.simple_server import make_server


class RabbitMQPartitionCollector:
    """Collects RabbitMQ partition/split-brain metrics through the management API."""

    def __init__(
        self,
        api_url: str,
        user: str,
        password: str,
        verify_tls: bool,
        ca_cert_file: str,
        client_cert_file: str,
        client_key_file: str,
        timeout_sec: float,
        cluster_name: str,
    ) -> None:
        self.api_url = api_url.rstrip("/")
        self.auth = (user, password)
        self.verify_tls = self._build_verify_param(verify_tls, ca_cert_file)
        self.client_cert = self._build_client_cert_param(client_cert_file, client_key_file)
        self.timeout_sec = timeout_sec
        self.cluster_name = cluster_name

    @staticmethod
    def _build_verify_param(verify_tls: bool, ca_cert_file: str):
        if ca_cert_file:
            return ca_cert_file
        return verify_tls

    @staticmethod
    def _build_client_cert_param(client_cert_file: str, client_key_file: str):
        if client_cert_file and client_key_file:
            return (client_cert_file, client_key_file)
        if client_cert_file:
            return client_cert_file
        return None

    def _fetch_nodes(self) -> List[Dict[str, Any]]:
        response = requests.get(
            f"{self.api_url}/api/nodes",
            auth=self.auth,
            verify=self.verify_tls,
            cert=self.client_cert,
            timeout=self.timeout_sec,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list):
            raise ValueError("RabbitMQ API /api/nodes returned unexpected payload")
        return payload

    def collect(self):
        split_brain_detected = 0
        scrape_success = 0
        api_up = 0

        partition_metric = GaugeMetricFamily(
            "rabbitmq_partitioned_nodes",
            "Number of nodes this RabbitMQ node reports in partition state",
            labels=["cluster", "node"],
        )

        try:
            nodes = self._fetch_nodes()
            api_up = 1
            scrape_success = 1

            for node in nodes:
                node_name = str(node.get("name", "unknown"))
                partitions = node.get("partitions") or []
                partition_count = len(partitions)
                if partition_count > 0:
                    split_brain_detected = 1
                partition_metric.add_metric(
                    [self.cluster_name, node_name],
                    partition_count,
                )

        except Exception:
            # Expose safe fallback values even on scrape/API errors.
            pass

        split_brain_metric = GaugeMetricFamily(
            "rabbitmq_cluster_split_brain",
            "1 if cluster has network partitions (split-brain risk), else 0",
            labels=["cluster"],
        )
        split_brain_metric.add_metric([self.cluster_name], split_brain_detected)

        api_up_metric = GaugeMetricFamily(
            "rabbitmq_management_api_up",
            "1 if RabbitMQ management API is reachable and returned valid data",
            labels=["cluster"],
        )
        api_up_metric.add_metric([self.cluster_name], api_up)

        scrape_success_metric = GaugeMetricFamily(
            "rabbitmq_partition_exporter_scrape_success",
            "1 if this scrape produced fresh partition data, else 0",
            labels=["cluster"],
        )
        scrape_success_metric.add_metric([self.cluster_name], scrape_success)

        yield partition_metric
        yield split_brain_metric
        yield api_up_metric
        yield scrape_success_metric


class MetricsApplication:
    def __init__(self, registry: CollectorRegistry):
        self.registry = registry

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "")
        if path == "/healthz":
            start_response("200 OK", [("Content-Type", "text/plain")])
            return [b"ok\n"]

        if path != "/metrics":
            start_response("404 Not Found", [("Content-Type", "text/plain")])
            return [b"not found\n"]

        data = generate_latest(self.registry)
        start_response("200 OK", [("Content-Type", CONTENT_TYPE_LATEST)])
        return [data]


def getenv_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


def main() -> None:
    api_url = os.getenv("RABBITMQ_API_URL", "http://127.0.0.1:15672")
    user = os.getenv("RABBITMQ_USER", "guest")
    password = os.getenv("RABBITMQ_PASSWORD", "guest")
    cluster_name = os.getenv("RABBITMQ_CLUSTER_NAME", "rabbitmq")

    listen_host = os.getenv("EXPORTER_LISTEN_HOST", "0.0.0.0")
    listen_port = int(os.getenv("EXPORTER_LISTEN_PORT", "9429"))

    verify_tls = getenv_bool("RABBITMQ_API_VERIFY_TLS", True)
    ca_cert_file = os.getenv("RABBITMQ_API_CA_CERT_FILE", "")
    client_cert_file = os.getenv("RABBITMQ_API_CLIENT_CERT_FILE", "")
    client_key_file = os.getenv("RABBITMQ_API_CLIENT_KEY_FILE", "")
    timeout_sec = float(os.getenv("RABBITMQ_API_TIMEOUT_SEC", "5"))

    registry = CollectorRegistry(auto_describe=False)
    registry.register(
        RabbitMQPartitionCollector(
            api_url=api_url,
            user=user,
            password=password,
            verify_tls=verify_tls,
            ca_cert_file=ca_cert_file,
            client_cert_file=client_cert_file,
            client_key_file=client_key_file,
            timeout_sec=timeout_sec,
            cluster_name=cluster_name,
        )
    )

    app = MetricsApplication(registry)
    httpd = make_server(listen_host, listen_port, app)

    print(
        f"rabbitmq-partition-exporter listening on {listen_host}:{listen_port}, "
        f"scraping {api_url}/api/nodes"
    )

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
