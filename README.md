# RabbitMQ Split-Brain Exporter

Микросервис для Prometheus, который опрашивает RabbitMQ Management API и отдает метрики о сетевых партициях (симптом split brain).

## Что проверяет

Сервис делает запрос к `GET /api/nodes` RabbitMQ Management API и анализирует поле `partitions` каждого узла.

Если хотя бы у одного узла `partitions` не пустой, метрика `rabbitmq_cluster_split_brain` будет равна `1`.

## Метрики

- `rabbitmq_partitioned_nodes{cluster,node}` — количество узлов в партиции по мнению конкретного узла.
- `rabbitmq_cluster_split_brain{cluster}` — `1`, если обнаружены партиции, иначе `0`.
- `rabbitmq_management_api_up{cluster}` — доступность RabbitMQ API (`1`/`0`).
- `rabbitmq_partition_exporter_scrape_success{cluster}` — успешность текущего скрейпа (`1`/`0`).

## Переменные окружения

- `RABBITMQ_API_URL` (по умолчанию `http://127.0.0.1:15672`)
- `RABBITMQ_USER` (по умолчанию `guest`)
- `RABBITMQ_PASSWORD` (по умолчанию `guest`)
- `RABBITMQ_CLUSTER_NAME` (по умолчанию `rabbitmq`)
- `RABBITMQ_API_VERIFY_TLS` (`true`/`false`, по умолчанию `true`)
- `RABBITMQ_API_CA_CERT_FILE` (опционально, путь к CA сертификату для валидации TLS)
- `RABBITMQ_API_CLIENT_CERT_FILE` (опционально, путь к клиентскому сертификату для mTLS)
- `RABBITMQ_API_CLIENT_KEY_FILE` (опционально, путь к клиентскому ключу для mTLS)
- `RABBITMQ_API_TIMEOUT_SEC` (по умолчанию `5`)
- `EXPORTER_LISTEN_HOST` (по умолчанию `0.0.0.0`)
- `EXPORTER_LISTEN_PORT` (по умолчанию `9429`)

## Запуск как sidecar

```yaml
containers:
  - name: rabbitmq
    image: rabbitmq:3.13-management
  - name: rabbitmq-split-brain-exporter
    image: your-registry/rabbitmq-split-brain-exporter:latest
    env:
      - name: RABBITMQ_API_URL
        value: https://127.0.0.1:15671
      - name: RABBITMQ_API_CA_CERT_FILE
        value: /etc/rabbitmq-certs/ca.crt
      - name: RABBITMQ_API_CLIENT_CERT_FILE
        value: /etc/rabbitmq-certs/client.crt
      - name: RABBITMQ_API_CLIENT_KEY_FILE
        value: /etc/rabbitmq-certs/client.key
      - name: RABBITMQ_USER
        valueFrom:
          secretKeyRef:
            name: rabbitmq-credentials
            key: username
      - name: RABBITMQ_PASSWORD
        valueFrom:
          secretKeyRef:
            name: rabbitmq-credentials
            key: password
    ports:
      - containerPort: 9429
    volumeMounts:
      - name: rabbitmq-certs
        mountPath: /etc/rabbitmq-certs
        readOnly: true
volumes:
  - name: rabbitmq-certs
    secret:
      secretName: rabbitmq-client-tls
```

> Если у вас только TLS-сервер без mTLS, достаточно смонтировать `ca.crt` и задать `RABBITMQ_API_CA_CERT_FILE`.

## Как монтировать сертификаты

Сам сертификат монтируется в контейнер обычным `volumeMount`, чаще всего из Kubernetes `Secret`.

Минимум для TLS-проверки сервера:
- смонтировать `ca.crt` в контейнер (например, `/etc/rabbitmq-certs/ca.crt`)
- указать `RABBITMQ_API_CA_CERT_FILE=/etc/rabbitmq-certs/ca.crt`
- использовать `https://...` в `RABBITMQ_API_URL`

Для mTLS дополнительно:
- смонтировать `client.crt` и `client.key`
- указать `RABBITMQ_API_CLIENT_CERT_FILE` и `RABBITMQ_API_CLIENT_KEY_FILE`

## Локальный запуск

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Проверка:

```bash
curl http://127.0.0.1:9429/metrics
```
